"""
RAG Pipeline 모듈
LangGraph 기반 CRAG (Corrective RAG) 패턴 구현
문서 관련성 평가 후, 없으면 웹 검색으로 폴백
상세한 디버깅 로그 포함
"""
from typing import List, Dict, Any, Literal
from typing_extensions import TypedDict
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_core.runnables import RunnablePassthrough
from langchain_community.retrievers import TavilySearchAPIRetriever
from pydantic import BaseModel, Field
from langgraph.graph import StateGraph, START, END
import os
import warnings
warnings.filterwarnings("ignore")


# ==================== State 정의 ====================
class CRAGState(TypedDict):
    """CRAG 파이프라인의 상태"""
    question: str
    documents: List[Document]
    filtered_documents: List[Document]
    web_search_needed: str
    context: str
    answer: str
    grade_results: List[str]
    sources: List[Dict[str, Any]]


class GradeDocuments(BaseModel):
    """문서 관련성 평가 결과"""
    binary_score: str = Field(
        description="문서가 질문과 관련이 있으면 'yes', 없으면 'no'"
    )


class LangGraphRAGPipeline:
    """
    LangGraph 기반 CRAG (Corrective RAG) 파이프라인
    
    문서 관련성을 평가하고, 관련 문서가 없으면 웹 검색으로 폴백하는 고급 RAG 시스템
    디버깅 로그를 상세히 표시합니다.
    """
    
    def __init__(
        self,
        retriever: BaseRetriever,
        llm_model: str = "gpt-4o-mini",
        temperature: float = 0.0,
        debug: bool = True
    ):
        """
        Args:
            retriever: 문서 검색기
            llm_model: LLM 모델 이름
            temperature: LLM temperature
            debug: 디버깅 로그 출력 여부
        """
        self.retriever = retriever
        self.llm = ChatOpenAI(model=llm_model, temperature=temperature)
        self.grader_llm = ChatOpenAI(model=llm_model, temperature=0)
        self.debug = debug
        
        # 웹 검색 설정
        try:
            self.web_search = TavilySearchAPIRetriever(k=3)
            self.web_search_available = True
            if self.debug:
                print("✅ Tavily 웹 검색 API 초기화 성공")
        except Exception as e:
            print(f"⚠️ 경고: 웹 검색 API 초기화 실패 - {str(e)}")
            self.web_search_available = False
        
        # 구조화된 grader 설정
        self.document_grader = self._setup_grader()
        
        # LangGraph 앱 구축
        self.app = self._build_graph()
    
    def _setup_grader(self):
        """문서 관련성 평가기 설정"""
        structured_grader = self.grader_llm.with_structured_output(GradeDocuments)
        
        grade_prompt = ChatPromptTemplate.from_messages([
            ("system", """당신은 검색된 문서가 사용자의 질문에 답변하는데 관련이 있는지 평가하는 전문가입니다.

평가 기준:
- 문서가 질문의 키워드나 의미와 연관되어 있으면 'yes'
- 답변에 도움이 될 가능성이 조금이라도 있으면 'yes'
- 완전히 무관한 내용이면 'no'

약간의 연관성이라도 있으면 'yes'를 반환하세요."""),
            ("human", """질문: {question}

문서 내용:
{document}

관련성 평가 (yes/no):""")
        ])
        
        return grade_prompt | structured_grader
    
    def _build_graph(self):
        """LangGraph 상태 그래프 구축"""
        workflow = StateGraph(CRAGState)
        
        # 노드들 정의
        workflow.add_node("retrieve", self._retrieve_node)
        workflow.add_node("grade_documents", self._grade_documents_node)
        workflow.add_node("web_search", self._web_search_node)
        workflow.add_node("generate", self._generate_node)
        
        # 엣지 설정
        workflow.add_edge(START, "retrieve")
        workflow.add_edge("retrieve", "grade_documents")
        workflow.add_conditional_edges(
            "grade_documents",
            self._decide_to_generate,
            {
                "generate": "generate",
                "web_search": "web_search"
            }
        )
        workflow.add_edge("web_search", "generate")
        workflow.add_edge("generate", END)
        
        return workflow.compile()
    
    def _retrieve_node(self, state: CRAGState) -> dict:
        """내부 문서 검색 노드"""
        question = state['question']
        
        if self.debug:
            print("\n" + "="*80)
            print("📍 [1/5] RETRIEVE NODE - 내부 벡터DB 검색")
            print("="*80)
            print(f"❓ 질문: {question}")
        
        documents = self.retriever.invoke(question)
        
        if self.debug:
            print(f"\n✅ 검색 완료: {len(documents)}개 문서 반환")
            for i, doc in enumerate(documents, 1):
                source = doc.metadata.get('file_name', 'unknown')
                content_preview = doc.page_content[:80].replace('\n', ' ')
                print(f"   [{i}] {source}")
                print(f"       내용: {content_preview}...")
        
        return {
            'documents': documents,
            'question': question
        }
    
    def _grade_documents_node(self, state: CRAGState) -> dict:
        """문서 관련성 평가 노드"""
        question = state['question']
        documents = state['documents']
        filtered_docs = []
        grade_results = []
        
        if self.debug:
            print("\n" + "="*80)
            print("📍 [2/5] GRADE DOCUMENTS NODE - LLM으로 문서 관련성 평가")
            print("="*80)
            print(f"❓ 질문: {question}")
            print(f"📊 평가할 문서 수: {len(documents)}개\n")
        
        for idx, doc in enumerate(documents, 1):
            try:
                source = doc.metadata.get('file_name', 'unknown')
                content_preview = doc.page_content[:60].replace('\n', ' ')
                
                if self.debug:
                    print(f"   📄 [{idx}] {source}")
                    print(f"       내용 미리보기: {content_preview}...")
                
                # LLM으로 관련성 평가
                score = self.document_grader.invoke({
                    'question': question,
                    'document': doc.page_content
                })
                grade = score.binary_score.lower().strip()
                
                if grade == 'yes':
                    filtered_docs.append(doc)
                    grade_results.append("relevant")
                    if self.debug:
                        print(f"       결과: ✅ 관련있음 (yes)")
                else:
                    grade_results.append("not_relevant")
                    if self.debug:
                        print(f"       결과: ❌ 관련없음 (no)")
            except Exception as e:
                print(f"       ⚠️ 평가 오류: {str(e)}")
                grade_results.append("error")
        
        # 관련 문서가 없으면 웹 검색 필요
        web_search_needed = "Yes" if len(filtered_docs) == 0 else "No"
        
        if self.debug:
            print(f"\n📊 평가 결과:")
            print(f"   ✅ 관련있는 문서: {len(filtered_docs)}개")
            print(f"   ❌ 관련없는 문서: {len(documents) - len(filtered_docs)}개")
            print(f"   🌐 웹 검색 필요: {web_search_needed}")
        
        return {
            "filtered_documents": filtered_docs,
            "web_search_needed": web_search_needed,
            "grade_results": grade_results
        }
    
    def _decide_to_generate(self, state: CRAGState) -> Literal["generate", "web_search"]:
        """다음 단계 결정 (생성 또는 웹 검색)"""
        web_search_needed = state["web_search_needed"]
        
        if self.debug:
            print("\n" + "="*80)
            print("📍 [3/5] DECISION NODE - 다음 루트 결정")
            print("="*80)
        
        if web_search_needed == "Yes" and self.web_search_available:
            if self.debug:
                print("🔀 결정: WEB_SEARCH 루트로 이동 (관련 문서 없음 + API 사용 가능)")
                print("   → 웹에서 추가 정보 검색")
            return "web_search"
        else:
            decision_reason = []
            if web_search_needed == "No":
                decision_reason.append("관련 문서 있음")
            if not self.web_search_available:
                decision_reason.append("웹 검색 API 불가")
            
            if self.debug:
                print(f"🔀 결정: GENERATE 루트로 이동 ({', '.join(decision_reason)})")
                print("   → 보유한 문서로 답변 생성")
            return "generate"
    
    def _web_search_node(self, state: CRAGState) -> dict:
        """웹 검색 노드"""
        question = state["question"]
        filtered_docs = state.get("filtered_documents", [])
        
        if self.debug:
            print("\n" + "="*80)
            print("📍 [4-1/5] WEB SEARCH NODE - Tavily API로 웹 검색")
            print("="*80)
            print(f"❓ 질문: {question}")
            print(f"📊 현재 보유 문서: {len(filtered_docs)}개\n")
        
        web_results = []
        try:
            if self.debug:
                print("🔍 Tavily API로 웹 검색 중...")
            
            # Tavily API로 웹 검색 수행
            web_results = self.web_search.invoke(question)
            
            if self.debug:
                print(f"✅ 웹 검색 완료: {len(web_results)}개 결과")
            
            # 웹 검색 결과를 Document로 변환
            for i, doc in enumerate(web_results, 1):
                if isinstance(doc, Document):
                    filtered_docs.append(doc)
                    if self.debug:
                        source = doc.metadata.get('source', 'web')
                        content_preview = doc.page_content[:70].replace('\n', ' ')
                        print(f"   [{i}] 🌐 {source}")
                        print(f"       내용: {content_preview}...")
            
            if self.debug:
                print(f"\n✅ 웹 검색 결과 통합 완료")
                print(f"📊 최종 문서 수: {len(filtered_docs)}개 ({len(filtered_docs) - len(state.get('filtered_documents', []))}개 추가)")
        except Exception as e:
            if self.debug:
                print(f"❌ 웹 검색 실패: {str(e)}")
                print("   → 기존 문서로 진행합니다")
        
        return {
            "filtered_documents": filtered_docs
        }
    
    def _generate_node(self, state: CRAGState) -> dict:
        """답변 생성 노드"""
        question = state["question"]
        filtered_documents = state['filtered_documents']
        
        if self.debug:
            print("\n" + "="*80)
            print("📍 [4-2/5] GENERATE NODE - 최종 답변 생성")
            print("="*80)
            print(f"❓ 질문: {question}")
            print(f"📄 사용할 문서: {len(filtered_documents)}개\n")
        
        # 컨텍스트 구성
        context = self._format_docs(filtered_documents)
        
        if self.debug:
            print(f"📝 컨텍스트 길이: {len(context)} 문자")
            print(f"   문서 구성: ", end="")
            for doc in filtered_documents[:3]:
                source = doc.metadata.get('file_name', doc.metadata.get('source', 'unknown'))
                print(f"[{source}] ", end="")
            if len(filtered_documents) > 3:
                print(f"... 외 {len(filtered_documents) - 3}개", end="")
            print("\n")
        
        # 답변 생성 프롬프트
        prompt = ChatPromptTemplate.from_messages([
            ("system", """당신은 제공된 문서를 기반으로 질문에 답변하는 AI 어시스턴트입니다.

규칙:
1. 반드시 제공된 문서(문맥)에 있는 정보만을 사용하여 답변하세요.
2. 문서에 없는 정보나 사실은 추측하지 마세요.
3. 문서에 정보가 충분하지 않으면, "제공된 문서에는 이 정보가 없습니다"라고 답변하세요.
4. 답변은 한국어로 명확하고 간결하게 작성하세요.
5. 가능하면 문서의 내용을 인용하여 답변하세요."""),
            ("human", """문맥(참고 문서):
{context}

질문: {question}

위 문맥을 바탕으로 질문에 답변하세요.""")
        ])
        
        if self.debug:
            print("🤖 LLM으로 답변 생성 중...")
        
        chain = prompt | self.llm | StrOutputParser()
        answer = chain.invoke({"context": context, "question": question})
        
        if self.debug:
            answer_preview = answer[:100].replace('\n', ' ')
            print(f"✅ 답변 생성 완료")
            print(f"   내용: {answer_preview}...\n")
        
        # 출처 정보 수집
        sources = []
        for doc in filtered_documents:
            source_type = doc.metadata.get('source', 'internal')
            sources.append({
                'file_name': doc.metadata.get('file_name', 'unknown'),
                'source_path': doc.metadata.get('source_path', 'unknown'),
                'department': doc.metadata.get('department', 'unknown'),
                'title': doc.metadata.get('title', 'unknown'),
                'type': source_type
            })
        
        return {
            "context": context,
            "answer": answer,
            "sources": sources
        }
    
    def _format_docs(self, docs: List[Document]) -> str:
        """검색된 문서들을 문자열로 포맷팅"""
        formatted = []
        for i, doc in enumerate(docs, 1):
            source = doc.metadata.get('file_name', doc.metadata.get('source', 'unknown'))
            department = doc.metadata.get('department', '')
            dept_str = f" ({department})" if department else ""
            formatted.append(
                f"[문서 {i} - {source}{dept_str}]\n{doc.page_content}"
            )
        return "\n\n---\n\n".join(formatted) if formatted else "검색된 문서가 없습니다."
    
    def rag_pipeline(self, query: str) -> str:
        """
        RAG 파이프라인 실행
        
        Args:
            query: 사용자 질문
            
        Returns:
            답변 문자열
        """
        try:
            if self.debug:
                print("\n" + "🚀"*40)
                print("🚀 RAG 파이프라인 시작 🚀".center(80))
                print("🚀"*40)
            
            initial_state = {
                "question": query,
                "documents": [],
                "filtered_documents": [],
                "web_search_needed": "No",
                "context": "",
                "answer": "",
                "grade_results": [],
                "sources": []
            }
            
            result = self.app.invoke(initial_state)
            
            if self.debug:
                print("\n" + "="*80)
                print("✅ 파이프라인 완료")
                print("="*80 + "\n")
            
            return result.get('answer', '답변을 생성할 수 없습니다.')
        except Exception as e:
            error_msg = f"오류가 발생했습니다: {str(e)}"
            if self.debug:
                print(f"\n❌ {error_msg}")
            return error_msg
    
    def rag_pipeline_with_sources(self, query: str) -> Dict[str, Any]:
        """
        RAG 파이프라인 실행 (출처 정보 포함)
        
        Args:
            query: 사용자 질문
            
        Returns:
            답변과 출처 정보를 포함한 딕셔너리
        """
        try:
            if self.debug:
                print("\n" + "🚀"*40)
                print("🚀 RAG 파이프라인 시작 (출처 정보 포함) 🚀".center(80))
                print("🚀"*40)
            
            initial_state = {
                "question": query,
                "documents": [],
                "filtered_documents": [],
                "web_search_needed": "No",
                "context": "",
                "answer": "",
                "grade_results": [],
                "sources": []
            }
            
            result = self.app.invoke(initial_state)
            
            if self.debug:
                print("\n" + "="*80)
                print("✅ 파이프라인 완료")
                print("="*80)
                print(f"📊 최종 결과:")
                print(f"   - 참고 문서: {len(result.get('sources', []))}개")
                sources = result.get('sources', [])
                for i, src in enumerate(sources[:5], 1):
                    print(f"   [{i}] {src['file_name']} ({src.get('type', 'unknown')})")
                print()
            
            return {
                'answer': result.get('answer', '답변을 생성할 수 없습니다.'),
                'sources': result.get('sources', []),
                'num_sources': len(result.get('sources', []))
            }
        except Exception as e:
            error_msg = f"오류가 발생했습니다: {str(e)}"
            if self.debug:
                print(f"\n❌ {error_msg}")
            return {
                'answer': error_msg,
                'sources': [],
                'num_sources': 0
            }


# 하위 호환성을 위한 기존 RAGPipeline 클래스 정의
class RAGPipeline:
    """
    RAG 파이프라인 클래스
    """
    def __init__(
        self,
        retriever: BaseRetriever,
        llm_model: str = "gpt-4o-mini",
        temperature: float = 0.0
    ):
        """
        Args:
            retriever: 문서 검색기
            llm_model: LLM 모델 이름
            temperature: LLM temperature
        """
        self.retriever = retriever
        self.llm = ChatOpenAI(model=llm_model, temperature=temperature)
        self.chain = self._build_chain()
    
    def _build_chain(self):
        """
        RAG 체인 구성
        """
        # Hallucination 방지를 위한 프롬프트
        prompt = ChatPromptTemplate.from_messages([
            ('system', '''당신은 제공된 문서를 기반으로 질문에 답변하는 AI 어시스턴트입니다.

중요한 규칙:
1. 반드시 제공된 문서(문맥)에 있는 정보만을 사용하여 답변하세요.
2. 문서에 없는 정보나 사실은 추측하지 마세요.
3. 문서에 정보가 충분하지 않거나 질문에 대한 답을 찾을 수 없으면, 솔직하게 "제공된 문서에는 이 정보가 없습니다" 또는 "문서를 확인할 수 없습니다"라고 답변하세요.
4. 답변은 한국어로 작성하세요.
5. 답변은 명확하고 간결하게 작성하세요.
6. 가능하면 문서의 내용을 인용하여 답변하세요.'''),
            ('human', '''문맥(참고 문서):
{context}

질문: {question}

위 문맥을 바탕으로 질문에 답변하세요. 문맥에 없는 내용은 답변하지 마세요.''')
        ])
        
        # 문서 포맷팅 함수
        def format_docs(docs: List[Document]) -> str:
            """검색된 문서들을 문자열로 포맷팅"""
            formatted = []
            for i, doc in enumerate(docs, 1):
                source = doc.metadata.get('file_name', 'unknown')
                department = doc.metadata.get('department', 'unknown')
                formatted.append(
                    f"[문서 {i} - 출처: {source}, 진료과: {department}]\n{doc.page_content}"
                )
            return "\n\n---\n\n".join(formatted)
        
        # RAG 체인 구성
        chain = (
            {
                "context": self.retriever | format_docs,
                "question": RunnablePassthrough()
            }
            | prompt
            | self.llm
            | StrOutputParser()
        )
        
        return chain
    
# 하위 호환성을 위한 기존 RAGPipeline 클래스 정의
class RAGPipeline:
    """
    기존 RAG 파이프라인 클래스 (하위 호환성)
    LangGraphRAGPipeline의 별칭으로 작동
    """
    def __init__(
        self,
        retriever: BaseRetriever,
        llm_model: str = "gpt-4o-mini",
        temperature: float = 0.0
    ):
        self._pipeline = LangGraphRAGPipeline(retriever, llm_model, temperature, debug=True)
    
    def rag_pipeline(self, query: str) -> str:
        return self._pipeline.rag_pipeline(query)
    
    def rag_pipeline_with_sources(self, query: str) -> Dict[str, Any]:
        return self._pipeline.rag_pipeline_with_sources(query)


def create_rag_pipeline(
    retriever: BaseRetriever,
    llm_model: str = "gpt-4o-mini",
    temperature: float = 0.0,
    use_langgraph: bool = True,
    debug: bool = True
) -> RAGPipeline:
    """
    RAG 파이프라인 생성
    
    Args:
        retriever: 문서 검색기
        llm_model: LLM 모델 이름
        temperature: LLM temperature
        use_langgraph: LangGraph CRAG 패턴 사용 여부 (기본값: True)
        debug: 디버깅 로그 출력 여부 (기본값: True)
        
    Returns:
        RAGPipeline 객체
    """
    return RAGPipeline(retriever, llm_model, temperature)


if __name__ == "__main__":
    # 테스트
    from embeddings import load_vectorstore, get_embedding_model
    from retrieval import create_retriever
    from dotenv import load_dotenv
    
    load_dotenv()
    
    # 벡터스토어 및 retriever 로드
    embedding_model = get_embedding_model("openai")
    vectorstore = load_vectorstore(
        embedding_model,
        persist_directory="./chroma_db",
        collection_name="rag_collection"
    )
    
    retriever = create_retriever(
        vectorstore,
        k=10,
        rerank_k=5,
        use_reranking=True,
        embedding_model=embedding_model
    )
    
    # LangGraph CRAG 파이프라인 생성
    print("LangGraph CRAG 파이프라인 초기화 중...\n")
    pipeline_crag = LangGraphRAGPipeline(retriever, debug=True)
    
    # 테스트 쿼리
    test_queries = [
        "강아지 몸에 두드러기가 났어요. 어떻게 하면 좋을까요?",
        "벼룩 알러지성 피부염의 증상은 무엇인가요?",
        "GPT-5의 최신 기능은?",  # 문서에 없는 쿼리 → 웹 검색 트리거
    ]
    
    for i, query in enumerate(test_queries, 1):
        print(f"\n\n{'#'*80}")
        print(f"# 테스트 {i}/{len(test_queries)}")
        print(f"{'#'*80}")
        
        result = pipeline_crag.rag_pipeline_with_sources(query)
        
        print(f"\n📋 최종 답변:")
        print(f"\n{result['answer']}\n")


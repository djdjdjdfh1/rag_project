"""
RAG Pipeline 모듈
전체 RAG 파이프라인 구현 및 hallucination 방지
"""
from typing import List, Dict, Any
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_core.runnables import RunnablePassthrough
import os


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
        
        # 검색 및 포맷팅을 수행하는 함수
        def retrieve_and_format(query: str) -> str:
            """쿼리를 받아서 관련 문서를 검색하고 포맷팅"""
            docs = self.retriever.invoke(query)
            return format_docs(docs)
        
        # RAG 체인 구성
        chain = (
            {
                "context": retrieve_and_format,
                "question": RunnablePassthrough()
            }
            | prompt
            | self.llm
            | StrOutputParser()
        )
        
        return chain
    
    def rag_pipeline(self, query: str) -> str:
        """
        RAG 파이프라인 실행
        
        Args:
            query: 사용자 질문
            
        Returns:
            답변 문자열
        """
        try:
            answer = self.chain.invoke(query)
            return answer
        except Exception as e:
            return f"오류가 발생했습니다: {str(e)}"
    
    def rag_pipeline_with_sources(self, query: str) -> Dict[str, Any]:
        """
        RAG 파이프라인 실행 (출처 정보 포함)
        
        Args:
            query: 사용자 질문
            
        Returns:
            답변과 출처 정보를 포함한 딕셔너리
        """
        try:
            # 답변 생성
            answer = self.chain.invoke(query)
            
            # 출처 정보 수집
            retrieved_docs = self.retriever.invoke(query)
            sources = []
            for doc in retrieved_docs:
                sources.append({
                    'file_name': doc.metadata.get('file_name', 'unknown'),
                    'source_path': doc.metadata.get('source_path', 'unknown'),
                    'department': doc.metadata.get('department', 'unknown'),
                    'title': doc.metadata.get('title', 'unknown'),
                    'content_preview': doc.page_content[:200] + "..."
                })
            
            return {
                'answer': answer,
                'sources': sources,
                'num_sources': len(sources)
            }
        except Exception as e:
            return {
                'answer': f"오류가 발생했습니다: {str(e)}",
                'sources': [],
                'num_sources': 0
            }


def create_rag_pipeline(
    retriever: BaseRetriever,
    llm_model: str = "gpt-4o-mini",
    temperature: float = 0.0
) -> RAGPipeline:
    """
    RAG 파이프라인 생성
    
    Args:
        retriever: 문서 검색기
        llm_model: LLM 모델 이름
        temperature: LLM temperature
        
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
        persist_directory="./test_chroma_db",
        collection_name="test_collection"
    )
    
    retriever = create_retriever(
        vectorstore,
        k=10,
        rerank_k=5,
        use_reranking=True,
        embedding_model=embedding_model
    )
    
    # RAG 파이프라인 생성
    pipeline = create_rag_pipeline(retriever)
    
    # 테스트 쿼리
    test_queries = [
        "벼룩 알러지성 피부염의 증상은 무엇인가요?",
        "개에서의 혈액형과 수혈에 대해 설명해주세요.",
        "알러지 반응의 단계를 설명해주세요."
    ]
    
    for query in test_queries:
        print(f"\n{'='*60}")
        print(f"질문: {query}")
        print(f"{'='*60}")
        result = pipeline.rag_pipeline_with_sources(query)
        print(f"답변: {result['answer']}")
        print(f"\n출처 수: {result['num_sources']}")
        for i, source in enumerate(result['sources'][:3], 1):
            print(f"  {i}. {source['file_name']} ({source['department']})")


"""
Retrieval 모듈
Top-K 검색 및 score threshold 기반 필터링
"""
from typing import List, Tuple, Optional, Dict, Any
import numpy as np
from langchain_core.documents import Document
from langchain_chroma import Chroma
from langchain_core.retrievers import BaseRetriever
from pydantic import ConfigDict, Field


class ThresholdRetriever(BaseRetriever):
    """
    Score threshold를 적용한 Retriever
    BaseRetriever를 상속받아 LangChain Runnable 인터페이스 구현
    """
    model_config = ConfigDict(arbitrary_types_allowed=True)
    
    # Pydantic 필드 선언
    vectorstore: Chroma = Field(..., description="Chroma 벡터스토어")
    top_k: int = Field(default=5, description="반환할 상위 문서 수")
    score_threshold: float = Field(default=0.5, description="유사도 점수 임계값")
    
    def __init__(
        self,
        vectorstore: Chroma,
        top_k: int = 5,
        score_threshold: float = 0.5,
        **kwargs
    ):
        """
        Args:
            vectorstore: Chroma 벡터스토어
            top_k: 반환할 상위 문서 수
            score_threshold: 유사도 점수 임계값 (0.5 이상만 관련 문서로 인정)
        """
        super().__init__(
            vectorstore=vectorstore,
            top_k=top_k,
            score_threshold=score_threshold,
            **kwargs
        )
    
    def _get_relevant_documents(self, query: str) -> List[Document]:
        """
        BaseRetriever의 추상 메서드 구현
        쿼리에 대해 검색 및 threshold 필터링 수행
        
        Args:
            query: 검색 쿼리
            
        Returns:
            Threshold 필터링된 Document 리스트 (최대 top_k개)
        """
        # similarity_search_with_score로 점수와 함께 검색
        # Chroma는 거리(distance)를 반환하므로, 유사도 점수로 변환 필요
        # distance가 작을수록 유사도가 높음
        results = self.vectorstore.similarity_search_with_score(query, k=self.top_k)
        
        # 거리를 유사도 점수로 변환 (1 - distance)
        # Chroma의 거리는 보통 0~2 범위이므로, 유사도 = 1 - (distance / 2)
        filtered_docs = []
        for doc, distance in results:
            # 거리를 유사도 점수로 변환 (cosine distance의 경우)
            # cosine distance = 1 - cosine similarity
            # 따라서 similarity = 1 - distance
            similarity_score = 1.0 - distance if distance <= 1.0 else max(0.0, 1.0 - distance)
            
            # threshold 이상인 문서만 추가
            if similarity_score >= self.score_threshold:
                # 메타데이터에 점수 저장
                doc.metadata['similarity_score'] = similarity_score
                filtered_docs.append(doc)
        
        return filtered_docs
    
    def retrieve_with_scores(self, query: str) -> List[Tuple[Document, float]]:
        """
        문서와 점수를 함께 반환하는 메서드
        
        Args:
            query: 검색 쿼리
            
        Returns:
            (Document, similarity_score) 튜플 리스트
        """
        results = self.vectorstore.similarity_search_with_score(query, k=self.top_k)
        
        doc_scores = []
        for doc, distance in results:
            similarity_score = 1.0 - distance if distance <= 1.0 else max(0.0, 1.0 - distance)
            
            if similarity_score >= self.score_threshold:
                doc.metadata['similarity_score'] = similarity_score
                doc_scores.append((doc, similarity_score))
        
        return doc_scores
    
    def retrieve(self, query: str) -> List[Document]:
        """
        호환성을 위한 retrieve 메서드
        """
        return self._get_relevant_documents(query)
    
    def invoke(self, query: str) -> List[Document]:
        """
        LangChain 호환성을 위한 invoke 메서드
        """
        return self._get_relevant_documents(query)


def create_retriever(
    vectorstore: Chroma,
    top_k: int = 5,
    score_threshold: float = 0.5,
    use_threshold: bool = True,
    embedding_model=None
) -> BaseRetriever:
    """
    Retriever 생성
    
    Args:
        vectorstore: Chroma 벡터스토어
        top_k: 반환할 상위 문서 수 (기본값: 5)
        score_threshold: 유사도 점수 임계값 (기본값: 0.5)
        use_threshold: Threshold 필터 사용 여부
        embedding_model: 임베딩 모델 (호환성을 위해 유지, 현재는 사용 안 함)
        
    Returns:
        Retriever 객체
    """
    if use_threshold:
        return ThresholdRetriever(
            vectorstore=vectorstore,
            top_k=top_k,
            score_threshold=score_threshold
        )
    else:
        # 기본 retriever 사용 (threshold 없이)
        return vectorstore.as_retriever(
            search_type="similarity",
            search_kwargs={"k": top_k}
        )


if __name__ == "__main__":
    # 테스트
    from embeddings import load_vectorstore, get_embedding_model
    from dotenv import load_dotenv
    
    load_dotenv()
    
    # 벡터스토어 로드
    embedding_model = get_embedding_model("openai")
    vectorstore = load_vectorstore(
        embedding_model,
        persist_directory="./test_chroma_db",
        collection_name="test_collection"
    )
    
    # Retriever 생성
    retriever = create_retriever(
        vectorstore,
        k=10,
        rerank_k=5,
        use_reranking=True,
        embedding_model=embedding_model
    )
    
    # 테스트 쿼리
    query = "벼룩 알러지성 피부염의 증상은 무엇인가요?"
    docs = retriever.invoke(query)
    
    print(f"Query: {query}")
    print(f"Retrieved {len(docs)} documents:")
    for i, doc in enumerate(docs, 1):
        print(f"\n{i}. {doc.page_content[:200]}...")
        print(f"   Source: {doc.metadata.get('file_name', 'unknown')}")


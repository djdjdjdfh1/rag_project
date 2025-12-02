"""
Retrieval 모듈
Top-K 검색 및 cosine similarity 기반 reranking
"""
from typing import List, Tuple, Optional
import numpy as np
from langchain_core.documents import Document
from langchain_chroma import Chroma
from langchain_core.retrievers import BaseRetriever
from sklearn.metrics.pairwise import cosine_similarity
from pydantic import ConfigDict


class RerankingRetriever(BaseRetriever):
    """
    Reranking을 적용한 Retriever
    BaseRetriever를 상속받아 LangChain Runnable 인터페이스 구현
    """
    model_config = ConfigDict(arbitrary_types_allowed=True)
    
    vectorstore: Chroma
    k: int = 10
    rerank_k: int = 5
    embedding_model: Optional[object] = None
    base_retriever: Optional[object] = None
    
    def __init__(
        self,
        vectorstore: Chroma,
        k: int = 10,
        rerank_k: int = 5,
        embedding_model=None,
        **kwargs
    ):
        """
        Args:
            vectorstore: Chroma 벡터스토어
            k: 초기 검색할 문서 수
            rerank_k: Reranking 후 반환할 문서 수
            embedding_model: 임베딩 모델 (reranking용)
        """
        base_retriever = vectorstore.as_retriever(
            search_type="similarity",
            search_kwargs={"k": k}
        )
        super().__init__(
            vectorstore=vectorstore,
            k=k,
            rerank_k=rerank_k,
            embedding_model=embedding_model,
            base_retriever=base_retriever,
            **kwargs
        )
    
    def _get_relevant_documents(self, query: str) -> List[Document]:
        """
        BaseRetriever의 추상 메서드 구현
        쿼리에 대해 검색 및 reranking 수행
        
        Args:
            query: 검색 쿼리
            
        Returns:
            Reranking된 Document 리스트
        """
        # 초기 검색
        docs = self.base_retriever.invoke(query)
        
        if len(docs) <= self.rerank_k:
            return docs
        
        # Reranking 수행
        reranked_docs = self._rerank(query, docs)
        
        return reranked_docs[:self.rerank_k]
    
    def _rerank(self, query: str, docs: List[Document]) -> List[Document]:
        """
        Cosine similarity 기반 reranking
        
        Args:
            query: 검색 쿼리
            docs: 검색된 문서 리스트
            
        Returns:
            Reranking된 문서 리스트
        """
        if not self.embedding_model:
            # 임베딩 모델이 없으면 원래 순서 반환
            return docs
        
        # 쿼리 임베딩
        query_embedding = np.array(self.embedding_model.embed_query(query))
        query_embedding = query_embedding.reshape(1, -1)
        
        # 문서 임베딩 및 유사도 계산
        doc_similarities = []
        for doc in docs:
            doc_embedding = np.array(self.embedding_model.embed_query(doc.page_content))
            doc_embedding = doc_embedding.reshape(1, -1)
            
            # Cosine similarity 계산
            similarity = cosine_similarity(query_embedding, doc_embedding)[0][0]
            doc_similarities.append((doc, similarity))
        
        # 유사도 기준으로 정렬 (내림차순)
        doc_similarities.sort(key=lambda x: x[1], reverse=True)
        
        # Document만 반환
        return [doc for doc, _ in doc_similarities]
    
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
    k: int = 10,
    rerank_k: int = 5,
    use_reranking: bool = True,
    embedding_model=None
) -> BaseRetriever:
    """
    Retriever 생성
    
    Args:
        vectorstore: Chroma 벡터스토어
        k: 초기 검색할 문서 수 (5-10 범위 권장)
        rerank_k: Reranking 후 반환할 문서 수
        use_reranking: Reranking 사용 여부
        embedding_model: 임베딩 모델 (reranking용)
        
    Returns:
        Retriever 객체
    """
    if use_reranking and embedding_model:
        return RerankingRetriever(
            vectorstore=vectorstore,
            k=k,
            rerank_k=rerank_k,
            embedding_model=embedding_model
        )
    else:
        # 기본 retriever 사용
        return vectorstore.as_retriever(
            search_type="similarity",
            search_kwargs={"k": rerank_k}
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


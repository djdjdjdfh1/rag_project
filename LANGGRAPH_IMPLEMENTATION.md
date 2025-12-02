# LangGraph CRAG 패턴 구현 가이드

## 📋 개요

`src/pipeline.py`에 **LangGraph 기반 CRAG (Corrective RAG) 패턴**을 구현했습니다. 이는 문서 검색 후 관련성을 평가하고, 관련 문서가 없을 경우 자동으로 웹 검색으로 폴백하는 고급 RAG 시스템입니다.

---

## 🎯 주요 기능

### 1. **문서 관련성 평가 (Document Grading)**
- LLM이 검색된 각 문서를 분석하여 질문과의 관련성 판단
- Pydantic 기반 구조화된 출력 (yes/no)
- 엄격하지 않은 평가 기준으로 유용한 정보는 최대한 포함

### 2. **웹 검색 폴백 (Web Search Fallback)**
- 관련 문서가 부족할 때 Tavily API를 사용한 웹 검색
- 웹 검색 결과를 자동으로 내부 문서와 통합
- API 불가 시 자동으로 폴백하여 안정성 보장

### 3. **상태 기반 워크플로우 (State-Based Workflow)**
- LangGraph의 StateGraph를 사용한 명확한 상태 관리
- 각 노드가 독립적으로 작동하여 디버깅 용이
- 조건부 분기로 동적 흐름 제어

---

## 🏗️ 아키텍처

```
START
  ↓
[RETRIEVE] → 내부 VectorDB에서 문서 검색
  ↓
[GRADE_DOCUMENTS] → LLM으로 각 문서의 관련성 평가
  ↓
  ├─ 관련 문서 있음 → [GENERATE]
  │
  └─ 관련 문서 없음 → [WEB_SEARCH] → Tavily API로 웹 검색
                          ↓
                    [GENERATE] → 내부 + 웹 문서 활용
  ↓
END
```

---

## 📦 구현된 클래스 및 함수

### `LangGraphRAGPipeline` 클래스

**주요 메서드:**

```python
# 기본 RAG 파이프라인 실행
answer = pipeline.rag_pipeline(query)

# 출처 정보 포함하여 실행
result = pipeline.rag_pipeline_with_sources(query)
# 반환값: {
#     'answer': str,           # 생성된 답변
#     'sources': List[Dict],   # 참고 문서 목록
#     'num_sources': int       # 참고 문서 수
# }
```

**내부 노드:**

1. **`_retrieve_node`**: VectorDB에서 문서 검색 (k=검색 개수)
2. **`_grade_documents_node`**: LLM으로 문서 관련성 평가
3. **`_decide_to_generate`**: 평가 결과에 따라 generate 또는 web_search로 분기
4. **`_web_search_node`**: Tavily API로 웹 검색 (관련 문서 부족 시)
5. **`_generate_node`**: 최종 답변 생성

### 상태 정의

```python
class CRAGState(TypedDict):
    question: str                          # 사용자 질문
    documents: List[Document]              # 검색된 문서
    filtered_documents: List[Document]     # 평가 통과한 문서
    web_search_needed: str                 # 웹 검색 필요 여부
    context: str                           # 답변 생성용 컨텍스트
    answer: str                            # 최종 답변
    grade_results: List[str]               # 각 문서의 평가 결과
    sources: List[Dict[str, Any]]          # 출처 정보
```

---

## 🔧 사용 방법

### 1. **기본 사용**

```python
from src.pipeline import LangGraphRAGPipeline
from src.retrieval import create_retriever
from src.embeddings import get_embedding_model, load_vectorstore

# 임베딩 모델 및 벡터스토어 설정
embedding_model = get_embedding_model("openai")
vectorstore = load_vectorstore(embedding_model, persist_directory="./chroma_db")

# Retriever 생성
retriever = create_retriever(vectorstore, k=10, rerank_k=5, use_reranking=True)

# LangGraph CRAG 파이프라인 생성
pipeline = LangGraphRAGPipeline(retriever)

# 질문 처리
result = pipeline.rag_pipeline_with_sources("의료 질문입니다")
print(result['answer'])
```

### 2. **main.py에서 통합 사용**

```bash
python main.py
```

**처리 절차:**
1. 벡터스토어 로드/생성
2. Retriever 설정
3. **LangGraph CRAG 파이프라인 초기화**
4. 예시 쿼리 실행
5. 대화형 모드 진입

### 3. **환경 설정**

**필수 환경변수 (.env 파일):**

```
OPENAI_API_KEY=sk-...
TAVILY_API_KEY=tvly-...  # 웹 검색 사용 시
```

---

## 🔄 워크플로우 예시

### 시나리오 1: 내부 문서에서 답변 가능
```
Q: "벼룩 알러지성 피부염의 증상은?"
  ├─ RETRIEVE: VectorDB에서 3개 문서 검색
  ├─ GRADE: 2개 문서가 'yes' (관련있음)
  ├─ DECISION: 관련 문서 있음 → GENERATE로 이동
  └─ GENERATE: 내부 문서만 사용하여 답변 생성
```

### 시나리오 2: 웹 검색 필요
```
Q: "최신 GPT-5 모델의 기능?"
  ├─ RETRIEVE: VectorDB에서 검색 (0개 관련)
  ├─ GRADE: 관련 문서 없음 'no'
  ├─ DECISION: WEB_SEARCH로 이동
  ├─ WEB_SEARCH: Tavily API로 웹 검색
  └─ GENERATE: 웹 결과 + 내부 문서 활용하여 답변
```

---

## ⚙️ 설정 파라미터

### `LangGraphRAGPipeline` 초기화

```python
pipeline = LangGraphRAGPipeline(
    retriever=retriever,           # 필수: 검색기
    llm_model="gpt-4o-mini",       # LLM 모델 (기본값)
    temperature=0.0                # 온도 값 (기본값: 0)
)
```

### Retriever 설정 (권장)

```python
retriever = create_retriever(
    vectorstore=vectorstore,
    k=10,                          # 초기 검색 문서 수
    rerank_k=5,                    # 최종 반환 문서 수
    use_reranking=True,            # Reranking 활성화
    embedding_model=embedding_model
)
```

---

## 📊 평가 기준

### 문서 관련성 평가 (Grading)

문서는 다음 기준으로 평가됩니다:

✅ **관련있음 (yes):**
- 문서가 질문의 키워드나 의미와 연관
- 답변에 도움이 될 가능성이 조금이라도 있음
- 배경 정보로 유용한 내용

❌ **관련없음 (no):**
- 질문과 완전히 다른 주제
- 키워드만 일치하고 맥락이 전혀 다름
- 답변에 도움이 되지 않음

> **Note:** 평가는 엄격하지 않게 수행되어 유용한 정보 손실을 방지합니다.

---

## 🌐 웹 검색 설정

### Tavily API 활성화

1. **API 키 발급**: https://tavily.com 에서 계정 생성
2. **.env 파일에 추가**:
   ```
   TAVILY_API_KEY=tvly-xxxxx
   ```
3. 자동 활성화됨

### 웹 검색 불가 시

웹 검색 API가 없거나 오류 발생 시:
- 경고 메시지 출력
- 내부 문서만으로 답변 생성
- 시스템 안정성 보장

---

## 🐛 트러블슈팅

### 1. "Tavily API not available"
```
해결책: 
- TAVILY_API_KEY 환경변수 확인
- API 키 유효성 확인
- 인터넷 연결 상태 확인
```

### 2. "Web search not added (no documents found)"
```
해결책:
- 검색어 확인
- Tavily API 결과 상태 확인
- 웹 검색 timeout 설정 검토
```

### 3. LangGraph 초기화 오류
```
해결책:
- langgraph 패키지 설치: pip install langgraph
- 버전 확인: pip show langgraph
- 의존성 업데이트: pip install -U langgraph
```

---

## 📈 성능 최적화 팁

1. **문서 수 조정**
   ```python
   retriever = create_retriever(
       vectorstore=vectorstore,
       k=5,        # 초기 검색 수 감소 (빠르지만 정확도 ↓)
       rerank_k=3  # 최종 문서 수 감소
   )
   ```

2. **평가 노드 병렬화** (추후)
   ```python
   # 여러 문서 평가를 비동기로 처리
   ```

3. **캐싱 활용**
   ```python
   # 동일 쿼리의 반복 호출 시 캐시 적용
   ```

---

## 📚 참고 자료

### 참조 파일
- `test/langgraph/1.LangGraph_RAG패턴.md` - 기본 개념
- `test/langgraph/2.LangGraph_CRAG패턴.md` - CRAG 상세 설명
- `test/langgraph/LangGraph_CRAG.py` - 구현 예시

### 공식 문서
- [LangGraph 문서](https://python.langchain.com/docs/langgraph/)
- [LangChain 문서](https://python.langchain.com)
- [Tavily Search API](https://tavily.com)

---

## ✨ 주요 개선사항

| 항목 | 기존 RAG | LangGraph CRAG |
|------|----------|----------------|
| 문서 평가 | 미지원 | LLM 기반 자동 평가 |
| 웹 검색 | 미지원 | Tavily API 통합 |
| 상태 관리 | 수동 | 자동 (StateGraph) |
| 조건부 분기 | 어려움 | 내장 지원 |
| 디버깅 | 어려움 | 노드별 추적 가능 |
| 확장성 | 제한적 | 높음 (노드 추가 용이) |

---

## 🚀 다음 단계

1. **강화 학습 기반 평가**: LLM 평가 결과 피드백으로 모델 개선
2. **멀티 에이전트**: 여러 검색 전략을 병렬로 실행
3. **응답 검증**: 생성된 답변의 hallucination 자동 검사
4. **캐싱 레이어**: 반복 쿼리 최적화

---

**마지막 업데이트**: 2025년 12월 2일
**버전**: 1.0.0 (LangGraph CRAG)

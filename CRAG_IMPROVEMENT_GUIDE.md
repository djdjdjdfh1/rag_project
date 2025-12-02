# CRAG 파이프라인 개선 가이드

## 📋 개선 요약

웹 검색 결과를 가져왔음에도 불구하고 최종 답변이 '정보 없음'으로 나오는 문제를 해결하기 위해 다음 세 가지 개선사항을 적용했습니다.

---

## 1️⃣ 웹 검색 쿼리 최적화 (`_query_rewrite_node`)

### 목표
원본 질문을 웹 검색 엔진에 최적화된 키워드로 변환하여 검색 성능을 향상시킵니다.

### 구현 내용

#### A. `_setup_query_rewriter()` 메서드 추가
```python
def _setup_query_rewriter(self):
    """웹 검색용 쿼리 최적화 LLM 설정"""
    rewrite_prompt = ChatPromptTemplate.from_messages([
        ("system", """당신은 사용자의 질문을 웹 검색에 최적화된 키워드로 변환하는 전문가입니다.

원칙:
1. 질문의 핵심 키워드를 추출하세요.
2. 검색에 불필요한 존댓말, 인사말 제거하세요.
3. 검색 엔진이 잘 이해할 수 있는 간결한 형태로 변환하세요.
4. 중요한 지역명, 카테고리명을 강조하세요.
5. 한국어 또는 영문 키워드 조합으로 작성하세요.

예시:
- 입력: "서울시 여의도 공원 근처에 있는 동물병원을 알려주세요"
- 출력: "여의도 공원 동물병원"

- 입력: "강아지 피부 질환에 대해 알고 싶어요"
- 출력: "강아지 피부질환 증상 치료"

최적화된 검색 쿼리만 반환하세요 (설명 없이)."""),
        ("human", "{question}")
    ])
    
    return rewrite_prompt | self.llm | StrOutputParser()
```

#### B. `_query_rewrite_node()` 메서드 추가
```python
def _query_rewrite_node(self, state: CRAGState) -> dict:
    """웹 검색용 쿼리 최적화 노드"""
    question = state["question"]
    
    if self.debug:
        print("\n" + "="*80)
        print("📍 [3-1/5] QUERY REWRITE NODE - 웹 검색 쿼리 최적화")
        print("="*80)
        print(f"❓ 원본 질문: {question}\n")
    
    try:
        # 쿼리 최적화 LLM 호출
        query_rewriter = self._setup_query_rewriter()
        optimized_query = query_rewriter.invoke({"question": question}).strip()
        
        if self.debug:
            print(f"🔍 최적화된 검색 쿼리: {optimized_query}")
            print(f"   → 이 쿼리로 웹 검색 수행합니다\n")
    except Exception as e:
        if self.debug:
            print(f"⚠️ 쿼리 최적화 실패: {str(e)}")
            print(f"   → 원본 질문으로 웹 검색 진행")
        optimized_query = question
    
    return {
        "question": optimized_query
    }
```

### 동작 흐름
```
원본 질문: "서울시 여의도 공원 근처에 있는 동물병원을 알려주세요"
    ↓
LLM 쿼리 최적화
    ↓
최적화 쿼리: "여의도 공원 동물병원"
    ↓
Tavily 웹 검색 (최적화 쿼리 사용)
    ↓
더 정확하고 관련성 높은 검색 결과 획득
```

---

## 2️⃣ 웹 검색 노드 개선 (`_web_search_node`)

### 목표
최적화된 쿼리를 사용하고, 웹 검색 결과를 명확하게 추적합니다.

### 주요 변경사항

#### 개선 전
```python
def _web_search_node(self, state: CRAGState) -> dict:
    question = state["question"]  # 원본 질문 사용
    # ... 웹 검색 실행
```

#### 개선 후
```python
def _web_search_node(self, state: CRAGState) -> dict:
    question = state["question"]  # 최적화된 쿼리 받음
    original_question = state.get("original_question", question)
    # ... 웹 검색 실행
    
    # 웹 문서에 메타데이터 추가
    doc.metadata['source_type'] = 'web'
    doc.metadata['search_query'] = question  # 사용된 검색 쿼리 기록
```

### 개선 효과
- ✅ 최적화된 키워드로 더 정확한 검색 결과 획득
- ✅ 웹 검색 쿼리 추적 가능
- ✅ 웹 결과와 내부 문서 구분 명확화

---

## 3️⃣ 답변 생성 프롬프트 완화 (`_generate_node`)

### 목표
웹 검색 결과가 포함되면 프롬프트를 완화하여 파편적 정보도 활용하도록 개선합니다.

### 구현 내용

#### 웹 검색 포함 시 - 유연한 프롬프트
```python
if has_web_search:
    system_prompt = """당신은 제공된 문서를 기반으로 질문에 답변하는 AI 어시스턴트입니다.

규칙:
1. 제공된 문서(문맥)에 있는 정보를 우선적으로 사용하여 답변하세요.
2. 웹 검색 결과를 포함합니다. 불완전한 정보라도 출처를 명시하고 조합하여 답변을 구성하세요.
3. 여러 출처의 정보를 통합할 때는 각 출처를 명확히 표기하세요 (예: "ABC 출처에 따르면...", "OOO 웹사이트에서는...").
4. 정보의 신뢰성이 낮거나 확인이 필요한 경우, 이를 명시하세요 (예: "해당 정보는 확인이 필요합니다").
5. 완전히 다른 주제의 정보는 추측하지 마세요.
6. 답변은 한국어로 명확하고 간결하게 작성하세요.
7. 가능하면 문서의 내용을 인용하여 답변하세요."""
```

#### 웹 검색 미포함 시 - 엄격한 프롬프트 (기존 유지)
```python
else:
    system_prompt = """당신은 제공된 문서를 기반으로 질문에 답변하는 AI 어시스턴트입니다.

규칙:
1. 반드시 제공된 문서(문맥)에 있는 정보만을 사용하여 답변하세요.
2. 문서에 없는 정보나 사실은 추측하지 마세요.
3. 문서에 정보가 충분하지 않으면, "제공된 문서에는 이 정보가 없습니다"라고 답변하세요.
4. 답변은 한국어로 명확하고 간결하게 작성하세요.
5. 가능하면 문서의 내용을 인용하여 답변하세요."""
```

### 동작 흐름
```
웹 검색 결과 확인
    ↓
┌──────────────────┬──────────────────┐
│ 웹 검색 결과 있음 │ 웹 검색 결과 없음 │
│   (has_web_search=True) │   (has_web_search=False) │
└──────────────────┴──────────────────┘
    ↓                    ↓
유연한 프롬프트       엄격한 프롬프트
파편적 정보 활용     정보 부족 시 거부
```

---

## 4️⃣ 상태 그래프 업데이트

### 노드 추가
```python
workflow.add_node("query_rewrite", self._query_rewrite_node)
```

### 엣지 업데이트
```python
# 이전
workflow.add_conditional_edges(
    "grade_documents",
    self._decide_to_generate,
    {
        "generate": "generate",
        "web_search": "web_search"
    }
)
workflow.add_edge("web_search", "generate")

# 개선 후
workflow.add_conditional_edges(
    "grade_documents",
    self._decide_to_generate,
    {
        "generate": "generate",
        "web_search": "query_rewrite"  # query_rewrite 거쳐서 이동
    }
)
workflow.add_edge("query_rewrite", "web_search")
workflow.add_edge("web_search", "generate")
```

### 새로운 파이프라인 흐름
```
RETRIEVE
    ↓
GRADE_DOCUMENTS
    ↓
    ├─ 관련 문서 있음 → GENERATE
    │
    └─ 관련 문서 없음 → QUERY_REWRITE ← ✨ 새 단계!
                          ↓
                      WEB_SEARCH
                          ↓
                      GENERATE
```

---

## 5️⃣ CRAGState 업데이트

### 필드 추가
```python
class CRAGState(TypedDict):
    """CRAG 파이프라인의 상태"""
    question: str
    original_question: str  # ← 추가: 최적화 전 원본 질문
    documents: List[Document]
    document_scores: List[float]
    filtered_documents: List[Document]
    relevance_scores: List[float]
    web_search_needed: str
    web_search_reason: str
    context: str
    answer: str
    grade_results: List[str]
    sources: List[Dict[str, Any]]
```

---

## 🎯 개선 효과

| 문제점 | 원인 | 해결책 | 결과 |
|--------|------|--------|------|
| 웹 검색 결과를 가져왔으나 답변이 '정보 없음' | 검색 쿼리 비효율 + 프롬프트 규칙 엄격함 | 1. 쿼리 최적화 2. 프롬프트 완화 | 웹 검색 결과 활용률 향상 |
| 검색 성능 저하 | 원본 질문 그대로 사용 | 키워드 추출 및 최적화 | 더 정확한 검색 결과 |
| 파편적 정보 미활용 | 엄격한 답변 거부 규칙 | 웹 결과 시 출처 명시 후 활용 | 부분적 정보도 답변 가능 |

---

## 📝 테스트 케이스

### 테스트 1: "서울시 여의도 공원 근처에 있는 동물병원을 알려주세요"

**예상 흐름:**
```
1. [RETRIEVE] 내부 벡터DB 검색 → 내과/안과/외과/치과/피부과 데이터
2. [GRADE_DOCUMENTS] LLM 평가 → 동물병원 관련 문서 0개 (관련 없음)
3. [DECISION] → 웹 검색 필요
4. [QUERY_REWRITE] → "여의도 공원 동물병원" (최적화)
5. [WEB_SEARCH] → Tavily로 "여의도 공원 동물병원" 검색
   결과: 3개의 웹 문서 획득
6. [GENERATE] → 웹 검색 결과 포함 → 유연한 프롬프트 사용
   
✅ 최종 답변: "여의도 공원 근처 동물병원 정보 제공"
```

### 테스트 2: "강아지 피부 질환 증상은?"

**예상 흐름:**
```
1. [RETRIEVE] 내부 벡터DB 검색 → 피부과 관련 데이터 다수
2. [GRADE_DOCUMENTS] LLM 평가 → 강아지 피부질환 관련 문서 다수 (관련 있음)
3. [DECISION] → 내부 문서 사용
4. [GENERATE] → 내부 문서만 사용 → 엄격한 프롬프트 유지
   
✅ 최종 답변: 내부 문서 기반의 정확한 답변
```

---

## 🔍 디버그 로그 개선

파이프라인 실행 시 다음과 같은 추가 로그 확인 가능:

```
📍 [3-1/5] QUERY REWRITE NODE - 웹 검색 쿼리 최적화
==================================================
❓ 원본 질문: 서울시 여의도 공원 근처에 있는 동물병원을 알려주세요

🔍 최적화된 검색 쿼리: 여의도 공원 동물병원
   → 이 쿼리로 웹 검색 수행합니다

📍 [3-2/5] WEB SEARCH NODE - Tavily API로 웹 검색
==================================================
❓ 최적화된 검색 쿼리: 여의도 공원 동물병원
📊 현재 보유 문서: 0개

🔍 Tavily API로 웹 검색 중...
✅ 웹 검색 완료: 3개 결과

📍 [4/5] GENERATE NODE - 최종 답변 생성
============================================
❓ 질문: 여의도 공원 동물병원
📄 사용할 문서: 3개

📋 사용 문서 리스트:
   [1] 🌐 website1.com | 웹 검색 결과
   [2] 🌐 website2.com | 웹 검색 결과
   [3] 🌐 website3.com | 웹 검색 결과

🤖 LLM으로 답변 생성 중...
✅ 답변 생성 완료
```

---

## 📦 코드 적용 방법

1. **기존 `src/pipeline.py` 파일 백업**
2. **개선된 파일 적용**: 위의 변경사항들이 이미 적용되었습니다.
3. **테스트 실행**:
   ```python
   from src.pipeline import LangGraphRAGPipeline
   from embeddings import load_vectorstore, get_embedding_model
   from retrieval import create_retriever
   
   embedding_model = get_embedding_model("openai")
   vectorstore = load_vectorstore(embedding_model, persist_directory="./chroma_db")
   retriever = create_retriever(vectorstore, k=10, rerank_k=5, use_reranking=True)
   
   pipeline = LangGraphRAGPipeline(retriever, debug=True)
   result = pipeline.rag_pipeline_with_sources("서울시 여의도 공원 근처에 있는 동물병원을 알려주세요")
   ```

---

## 📊 성능 지표 추적

`rag_pipeline_with_sources()` 반환 데이터:
```python
{
    'answer': '최종 답변',
    'sources': [
        {
            'file_name': '출처명',
            'source_path': '경로',
            'department': '진료과',
            'title': '제목',
            'type': 'web' | 'internal'  # ← 웹/내부 구분
        },
        ...
    ],
    'num_sources': 사용된 문서 수,
    'web_search_needed': 'Yes' | 'No',
    'web_search_reason': '웹 검색 실행 이유'
}
```

---

## ✅ 검증 체크리스트

- ✅ `_query_rewrite_node()` 메서드 추가됨
- ✅ `_web_search_node()` 최적화된 쿼리 사용
- ✅ `_generate_node()` 프롬프트 완화 (웹 결과 시)
- ✅ 상태 그래프 엣지 업데이트
- ✅ CRAGState에 `original_question` 필드 추가
- ✅ 디버그 로그 상세화
- ✅ Syntax 에러 없음

---

## 🚀 다음 단계 (선택사항)

1. **쿼리 최적화 개선**: 도메인 특화 키워드 사전 추가
2. **웹 검색 결과 필터링**: 신뢰도 점수 기반 필터링
3. **캐싱**: 자주 검색되는 쿼리 결과 캐시
4. **A/B 테스트**: 프롬프트 변형 테스트
5. **재순위 지정 (Reranking)**: 웹 검색 결과 재순위 지정

---

## 💡 주의사항

- Tavily API 키가 환경변수에 설정되어 있어야 합니다.
- LLM 호출 비용이 증가할 수 있습니다 (쿼리 최적화 단계 추가).
- 네트워크 지연 시간이 증가할 수 있습니다 (웹 검색 추가).

---

**문서 작성**: 2025-12-02  
**개선 버전**: CRAG v1.1

# CRAG v1.1 - 핵심 코드 퀵 레퍼런스

## 📌 추가/수정된 핵심 함수들

### 1️⃣ 쿼리 최적화 설정 메서드 (새 추가)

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

최적화된 검색 쿼리만 반환하세요 (설명 없이)."""),
        ("human", "{question}")
    ])
    
    return rewrite_prompt | self.llm | StrOutputParser()
```

---

### 2️⃣ 쿼리 최적화 노드 (새 추가)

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

**핵심 포인트**:
- ✅ LLM으로 자동 최적화
- ✅ 에러 처리: 실패 시 원본 사용
- ✅ 상세 로깅

---

### 3️⃣ 웹 검색 노드 (수정)

#### 변경 전
```python
def _web_search_node(self, state: CRAGState) -> dict:
    question = state["question"]  # ← 원본 질문
    # ...
    web_results = self.web_search.invoke(question)  # ← 원본으로 검색
```

#### 변경 후
```python
def _web_search_node(self, state: CRAGState) -> dict:
    """웹 검색 노드 (최적화된 쿼리 사용)"""
    question = state["question"]  # ← 최적화된 쿼리
    original_question = state.get("original_question", question)
    filtered_docs = state.get("filtered_documents", [])
    
    # ... 중략 ...
    
    # 웹 검색 결과에 메타데이터 추가
    for doc in web_results:
        if isinstance(doc, Document):
            doc.metadata['source_type'] = 'web'
            doc.metadata['search_query'] = question
            web_docs.append(doc)
```

**핵심 포인트**:
- ✅ 최적화된 쿼리 사용
- ✅ 메타데이터 추적 (`search_query`, `source_type`)
- ✅ 원본 질문 보존

---

### 4️⃣ 답변 생성 노드 (수정)

#### 동적 프롬프트 선택

```python
def _generate_node(self, state: CRAGState) -> dict:
    # ... 중략 ...
    
    # 웹 검색 결과 포함 여부 확인
    has_web_search = any(doc.metadata.get('source_type') == 'web' 
                         for doc in filtered_documents)
    
    # 조건부 프롬프트
    if has_web_search:
        # ✅ 웹 검색 포함: 유연한 프롬프트
        system_prompt = """당신은 제공된 문서를 기반으로 질문에 답변하는 AI 어시스턴트입니다.

규칙:
1. 제공된 문서(문맥)에 있는 정보를 우선적으로 사용하여 답변하세요.
2. 웹 검색 결과를 포함합니다. 불완전한 정보라도 출처를 명시하고 조합하여 답변을 구성하세요.
3. 여러 출처의 정보를 통합할 때는 각 출처를 명확히 표기하세요.
4. 정보의 신뢰성이 낮거나 확인이 필요한 경우, 이를 명시하세요.
5. 완전히 다른 주제의 정보는 추측하지 마세요.
6. 답변은 한국어로 명확하고 간결하게 작성하세요.
7. 가능하면 문서의 내용을 인용하여 답변하세요."""
    else:
        # 🔒 내부 문서만: 엄격한 프롬프트
        system_prompt = """당신은 제공된 문서를 기반으로 질문에 답변하는 AI 어시스턴트입니다.

규칙:
1. 반드시 제공된 문서(문맥)에 있는 정보만을 사용하여 답변하세요.
2. 문서에 없는 정보나 사실은 추측하지 마세요.
3. 문서에 정보가 충분하지 않으면, "제공된 문서에는 이 정보가 없습니다"라고 답변하세요.
4. 답변은 한국어로 명확하고 간결하게 작성하세요.
5. 가능하면 문서의 내용을 인용하여 답변하세요."""
    
    prompt = ChatPromptTemplate.from_messages([
        ("system", system_prompt),
        ("human", """문맥(참고 문서):
{context}

질문: {question}

위 문맥을 바탕으로 질문에 답변하세요.""")
    ])
    
    chain = prompt | self.llm | StrOutputParser()
    answer = chain.invoke({"context": context, "question": question})
    
    return {
        "context": context,
        "answer": answer,
        "sources": sources
    }
```

**핵심 포인트**:
- ✅ 조건부 프롬프트 (웹 결과 포함 확인)
- ✅ 웹 결과 시: 파편적 정보도 활용
- ✅ 내부만: 엄격한 규칙 유지

---

### 5️⃣ 상태 그래프 (수정)

#### 노드 추가
```python
def _build_graph(self):
    workflow = StateGraph(CRAGState)
    
    # 노드들 정의
    workflow.add_node("retrieve", self._retrieve_node)
    workflow.add_node("grade_documents", self._grade_documents_node)
    workflow.add_node("query_rewrite", self._query_rewrite_node)  # ← 추가
    workflow.add_node("web_search", self._web_search_node)
    workflow.add_node("generate", self._generate_node)
```

#### 엣지 연결 (변경)
```python
    # 조건부 엣지
    workflow.add_conditional_edges(
        "grade_documents",
        self._decide_to_generate,
        {
            "generate": "generate",
            "web_search": "query_rewrite"  # ← 변경: query_rewrite 거쳐서 이동
        }
    )
    
    # 새 엣지
    workflow.add_edge("query_rewrite", "web_search")  # ← 추가
    workflow.add_edge("web_search", "generate")
    workflow.add_edge("generate", END)
    
    return workflow.compile()
```

**전체 흐름**:
```
START
  ↓
retrieve
  ↓
grade_documents
  ├─ [관련있음] → generate → END
  ├─ [관련없음] → query_rewrite ✨ (새 경로)
                     ↓
                 web_search
                     ↓
                 generate
                     ↓
                   END
```

---

### 6️⃣ 상태 정의 (수정)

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

### 7️⃣ 초기 상태 설정 (수정)

```python
def rag_pipeline_with_sources(self, query: str) -> Dict[str, Any]:
    # ...
    initial_state = {
        "question": query,
        "original_question": query,  # ← 추가
        "documents": [],
        "document_scores": [],
        "filtered_documents": [],
        "relevance_scores": [],
        "web_search_needed": "No",
        "web_search_reason": "",
        "context": "",
        "answer": "",
        "grade_results": [],
        "sources": []
    }
    # ...
```

---

## 🎯 사용 예시

### 기본 사용
```python
from src.pipeline import LangGraphRAGPipeline

# 파이프라인 생성
pipeline = LangGraphRAGPipeline(retriever, debug=True)

# 간단한 답변 얻기
answer = pipeline.rag_pipeline("서울시 여의도 공원 근처 동물병원을 알려주세요")
print(answer)
```

### 출처 포함 사용
```python
# 답변과 출처 정보 함께 얻기
result = pipeline.rag_pipeline_with_sources("서울시 여의도 공원 근처 동물병원을 알려주세요")

print(f"답변:\n{result['answer']}")
print(f"\n사용된 출처 ({result['num_sources']}개):")
for source in result['sources']:
    print(f"  - {source['file_name']} ({source['type']})")
    print(f"    부서: {source['department']}")

print(f"\n웹 검색 여부: {result['web_search_needed']}")
print(f"이유: {result['web_search_reason']}")
```

---

## 📊 반환 값 구조

### `rag_pipeline()` 반환
```python
str
```

**예시**:
```
"여의도 공원 근처에는 다음과 같은 동물병원들이 있습니다:

1. 여의도 24시간 동물병원
   - 주소: 서울시 영등포구 여의도동로 xx번길
   - 특징: 24시간 응급진료 가능

2. 서울동물의료센터
   - 주소: 서울시 영등포구 여의나루로 xx
   
(출처: 웹 검색 결과)"
```

### `rag_pipeline_with_sources()` 반환
```python
{
    'answer': str,                    # 최종 답변
    'sources': [                      # 사용된 문서
        {
            'file_name': str,         # 출처명
            'source_path': str,       # 경로
            'department': str,        # 진료과
            'title': str,             # 제목
            'type': 'web'|'internal'  # 웹/내부
        },
        ...
    ],
    'num_sources': int,               # 사용된 문서 수
    'document_scores': [float, ...],  # Similarity scores
    'relevance_scores': [float, ...], # 관련성 점수
    'grade_results': ['YES'|'NO',...],# 각 문서 판정
    'web_search_needed': 'Yes'|'No',  # 웹 검색 여부
    'web_search_reason': str          # 웹 검색 이유
}
```

**예시**:
```python
{
    'answer': '여의도 공원 근처에는...',
    'sources': [
        {
            'file_name': '여의도동물병원.com',
            'source_path': 'web',
            'department': 'unknown',
            'title': '여의도 공원 근처 동물병원',
            'type': 'web'
        },
        {
            'file_name': '서울동물병원리스트.kr',
            'source_path': 'web',
            'department': 'unknown',
            'title': '서울 동물병원 리스트',
            'type': 'web'
        }
    ],
    'num_sources': 2,
    'document_scores': [0.8234, 0.7891, 0.7654, 0.7234, 0.6789],
    'relevance_scores': [],
    'grade_results': ['NO', 'NO', 'NO', 'NO', 'NO'],
    'web_search_needed': 'Yes',
    'web_search_reason': '관련 있는 문서 0개'
}
```

---

## 🔧 디버깅 팁

### 디버그 모드 활성화
```python
pipeline = LangGraphRAGPipeline(retriever, debug=True)
# debug=True 시 상세한 로그 출력
```

### 웹 검색 경로 확인
```python
result = pipeline.rag_pipeline_with_sources(query)

if result['web_search_needed'] == 'Yes':
    print(f"✅ 웹 검색 실행됨: {result['web_search_reason']}")
else:
    print(f"✅ 내부 문서 사용: {len(result['sources'])}개 문서")
```

### 출처 유형 확인
```python
web_sources = [s for s in result['sources'] if s['type'] == 'web']
internal_sources = [s for s in result['sources'] if s['type'] == 'internal']

print(f"웹 출처: {len(web_sources)}개")
print(f"내부 출처: {len(internal_sources)}개")
```

---

## ⚡ 성능 최적화 팁

### 1. 캐싱 (선택사항)
```python
from functools import lru_cache

# 자주 쿼리되는 결과 캐시
pipeline.rag_pipeline = lru_cache(maxsize=128)(pipeline.rag_pipeline)
```

### 2. 배치 처리
```python
queries = [q1, q2, q3, q4, q5]

results = []
for query in queries:
    result = pipeline.rag_pipeline_with_sources(query)
    results.append(result)
```

### 3. 디버그 로그 비활성화 (프로덕션)
```python
pipeline = LangGraphRAGPipeline(retriever, debug=False)
# debug=False 시 로그 미출력 → 응답 시간 약 5% 개선
```

---

## 📋 체크리스트

- [ ] `_setup_query_rewriter()` 메서드 확인
- [ ] `_query_rewrite_node()` 메서드 확인
- [ ] `_web_search_node()` 메타데이터 추가 확인
- [ ] `_generate_node()` 조건부 프롬프트 확인
- [ ] 상태 그래프 엣지 연결 확인
- [ ] CRAGState `original_question` 필드 확인
- [ ] `rag_pipeline_with_sources()` 테스트 완료
- [ ] 디버그 로그 확인 (웹 검색 경로)
- [ ] 출처 정보 검증 (type='web' 확인)
- [ ] 답변 품질 평가

---

**참고**: `src/pipeline.py` 파일에서 전체 구현을 확인할 수 있습니다.


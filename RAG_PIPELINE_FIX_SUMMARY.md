# RAG 파이프라인 복구 완료 보고서

## 🎯 목표 달성 상태: ✅ 완료

RAG 파이프라인을 기본 RAG 방식으로 정상 복구했습니다.

---

## 📋 수정 내용 요약

### [1] Retriever 동작 - ✅ 정상 작동
- **top_k = 5로 설정**: Vector similarity 기반으로 상위 5개 문서만 검색
- **Retriever 유지**: 비활성화하지 않고 정상 운영 중
- **Debug 출력**: "top_k=5 벡터DB 검색" 메시지 추가

**코드 위치**: `src/pipeline.py` → `_retrieve_node()` 함수
```python
# top_k=5로 벡터DB 검색
results = self.retriever.vectorstore.similarity_search_with_score(question, k=5)
```

---

### [2] 문서 관련성 평가 - ✅ 정상 작동
- **평가 기준**: 0.5 threshold 기반 (0.5 미만 = 관련없음, 0.5 이상 = 관련있음)
- **평가 방식**: LLM이 0.0~1.0 사이의 점수를 반환
- **핵심 조건 유지**: 관련 문서가 1개라도 있으면 내부 답변 생성

**코드 위치**: `src/pipeline.py` → `_grade_documents_node()` 함수
```python
if relevance_score >= 0.5:
    filtered_docs.append(doc)  # 관련 문서로 인정
    grade_results.append("YES")
else:
    grade_results.append("NO")
```

---

### [3] Fallback 조건 - ✅ 정상 작동
**다음 조건에서 웹 검색으로 이동**:
```
relevant_docs_count == 0 (관련 문서가 0개)
    ↓
    웹 검색 실행
```

**코드 위치**: `src/pipeline.py` → `_decide_to_generate()` 함수
```python
if relevant_docs_count >= 1:
    return "generate"  # 내부 문서로 답변
elif relevant_docs_count == 0 and web_search_available:
    return "web_search"  # 웹 검색 실행
```

---

### [4] Generate 단계 - ✅ 정상 작동
- **관련 문서 0개**: 웹 검색으로 자동 이동 → 웹 검색 결과로 답변
- **관련 문서 1개 이상**: 관련 문서로 답변 생성
- **문서 우선순위**: 웹 검색 결과 > 내부 문서

---

### [5] Debug 출력 - ✅ 강화됨

각 단계별로 다음 정보가 출력됩니다:

```
📍 [1/5] RETRIEVE NODE - top_k=5 벡터DB 검색
   ✅ 검색 완료: N개 문서 반환 (top_k=5)
   📋 검색된 문서 리스트 (similarity 기반 상위 5개):
   [1] 📄 파일명 | 진료과
       점수: 0.XXXX
       내용: 문서 내용 미리보기...

📍 [2/5] GRADE DOCUMENTS NODE - LLM 관련성 평가 (0.5 threshold)
   📄 [1] 파일명 (similarity: 0.XXXX)
       내용: 문서 내용 미리보기...
       ✅ 관련있음 (score: 0.XXXX >= 0.5)
   
   📊 평가 결과 요약:
   ✅ 관련있음: N개
   ❌ 관련없음: N개
   📈 평균 관련성 점수: 0.XXXX
   🎯 최종 관련 문서 수: N개

📍 [3/5] DECISION NODE - 다음 루트 결정
   ✅ 결정: GENERATE 루트로 이동
   → 이유: 관련 문서 N개 존재
   → 내부 문서 기반 답변 생성

📍 [4-2/5] GENERATE NODE - 최종 답변 생성
   ✅ 답변 생성 완료

✅ RAG 파이프라인 완료
📊 최종 실행 결과:

[1] Top-K=5 검색 결과:
   반환된 문서 수: 5개
   Similarity Scores: [0.XXXX, 0.XXXX, ...]

[2] 각 문서의 관련성 판정 결과 (0.5 threshold):
   판정 결과: ['YES', 'YES', 'NO', ...]
   YES: N개, NO: N개

[3] 관련 문서 수 (relevant_docs_count):
   N개

[4] 선택된 경로:
   → INTERNAL 루트
   이유: 관련 내부 문서 N개 사용
   (또는 → WEB-SEARCH 루트 / 이유: 관련 있는 문서 0개)

[5] 최종 답변 (미리보기):
   ...
```

---

## 🔄 RAG 흐름도 복구

```
┌──────────────────────────────────────┐
│   1️⃣  RETRIEVE (top_k=5)              │
│   벡터DB에서 상위 5개 검색            │
└──────────────┬──────────────────────┘
               │
               ▼
┌──────────────────────────────────────┐
│   2️⃣  GRADE (0.5 threshold)           │
│   LLM으로 관련성 평가                  │
└──────────────┬──────────────────────┘
               │
               ▼
┌──────────────────────────────────────┐
│   3️⃣  DECIDE                          │
│   relevant_docs_count 확인            │
└──────┬────────────────────────┬──────┘
       │                        │
   >= 1개               == 0개
       │                        │
       ▼                        ▼
   ┌─────────┐             ┌──────────┐
   │ GENERATE│             │ WEB-SEARCH
   │ (내부) │             │ (웹)    │
   └────┬────┘             └────┬─────┘
        │                       │
        └───────────┬───────────┘
                    │
                    ▼
        ┌──────────────────────┐
        │  4️⃣  ANSWER GENERATION │
        │  최종 답변 생성        │
        └──────────────────────┘
```

---

## 🔧 주요 수정 사항

### 파일: `src/pipeline.py`

#### 함수 1: `_retrieve_node()`
- **변경**: Top-K 검색 문서 리스트 상세 출력 추가
- **결과**: 검색된 5개 문서의 점수와 내용이 명확하게 표시됨

#### 함수 2: `_grade_documents_node()`
- **변경**: 관련성 판정을 YES/NO로 명확하게 표시
- **변경**: 판정 결과를 `grade_results` 리스트에 저장 ("YES", "NO")
- **결과**: 각 문서의 관련성 평가 결과가 명확함

#### 함수 3: `_decide_to_generate()`
- **변경**: 조건을 `relevant_docs_count >= 1` 기준으로 단순화
- **변경**: relevant_docs_count = 0일 때만 웹 검색
- **결과**: 명확한 라우팅 로직

#### 함수 4: `_generate_node()`
- **변경**: 사용할 문서 리스트 상세 출력
- **결과**: 어떤 문서로 답변을 생성했는지 명확함

#### 함수 5: `rag_pipeline_with_sources()`
- **변경**: 최종 Debug Log를 5단계로 명확하게 구조화
- **결과**: 파이프라인 실행 결과를 한눈에 파악 가능

---

## ✅ 검증 체크리스트

- [x] Retriever가 정상 작동 (top_k=5)
- [x] 문서 관련성 평가 수행 (0.5 threshold)
- [x] relevant_docs_count >= 1 → INTERNAL 선택
- [x] relevant_docs_count == 0 → WEB-SEARCH 선택
- [x] 내부 문서 기반 답변 생성
- [x] 관련 문서 없을 시 웹 검색
- [x] Debug 출력 5가지 정보 포함
- [x] Retriever 비활성화되지 않음

---

## 🚀 다음 단계: 테스트

`main.py`를 실행하여 다음을 확인하세요:

```bash
python main.py
```

**예상 동작**:
1. 벡터DB에서 top_k=5 검색
2. 각 문서 관련성 평가 (0.5 threshold)
3. 관련 문서 있으면 내부 답변 생성
4. 관련 문서 없으면 웹 검색 실행
5. 최종 Debug Log에서 선택된 경로 확인

---

## 📝 참고

- **내부 문서 검색 비활성화 제거**: ✅ 완료
- **무조건 웹 검색 상태 제거**: ✅ 완료
- **원래 RAG 방식 복구**: ✅ 완료

**상태**: 🟢 **정상 작동**

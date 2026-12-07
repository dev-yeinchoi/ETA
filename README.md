# ETA: Evidence Trace Assistant

내 논문 파일 하나(.pdf, .docx)를 올리면, 원고 속 인용이 지금의 주장을 원문으로 뒷받침하는지 판정하고, 근거가 약하거나 없는 주장에는 논문을 추천하는 연구 도구.

- 인용이 있으면: 인용 논문 원문을 자동으로 구해(OpenAlex → 오픈 액세스 PDF) 주장-인용 쌍마다 판정, 근거 구절, 페이지를 보여주고 추천까지 붙인다.
- 인용이 없으면: 원고의 선행연구 주장마다 추천 논문만 보여준다.

기획 문서(PRD): https://claude.ai/artifact/AeJMYYhJsSsvqnXz3vfCrK

## 실행 (로컬)

```bash
# Python API
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env        # GEMINI_API_KEY, GEMINI_MODEL, OPENALEX_EMAIL 입력
set -a; source .env; set +a
npm run api                 # http://127.0.0.1:8000

# 화면 (다른 터미널)
npm install
npm run dev                 # http://localhost:3000  (/api/py/* 요청은 8000번으로 넘어감)
```

키 없이 화면만 확인하려면 `ETA_FAKE_LLM=1 npm run api`로 가짜 모델을 쓴다.

## 구조

```text
app/                Next.js 화면 (page.tsx: 업로드·진행, Dashboard.tsx: 결과)
lib/run.ts          분석 흐름: 단계마다 /api/py/* 호출 (추출 → 원문 확보 → 쌍별 판정 → 추천)
lib/report.ts       HTML 보고서 (분석 데이터도 함께 담음)
lib/history.ts      분석 기록 (브라우저에 저장)
api/index.py        Vercel Python 함수 (FastAPI). eta 패키지를 감싼 단계별 API
eta/extract.py      파일 읽기, 섹션·문장·인용·참고문헌, 문장 역할, 근거 공백
eta/fetch.py        OpenAlex 검색, 오픈 액세스 PDF 다운로드, 캐시
eta/judge.py        Gemini 판정, 원문 대조, 페이지 찾기
eta/rules.py        과장 경고 규칙, 모든 지표 계산
eta/recommend.py    검색어 생성 → OpenAlex 후보 → 순위
eta/compare.py      두 버전의 문장 짝짓기, 판정 변화 (평가 스크립트용. 화면에서는 뺐다)
eta/pipeline.py     한 번에 돌리는 흐름 (평가 스크립트, Streamlit 버전에서 사용)
streamlit/app.py    Streamlit 대비 버전 (Vercel이 안 될 때)
scripts/            데모 원고 생성, 평가
public/samples/     데모 원고 내려받기용
public/results/     저장된 데모 결과 (화면의 '저장된 결과' 버튼)
```

## 데모 데이터와 평가

- `data/samples/`: 데모용 가상 연구계획서 3판본. `draft_v1`(수정 전), `draft_v2`(수정 후, C4·C8을 일부러 과장), `draft_nocite`(인용과 참고문헌을 지운 판본).
- 인용 논문: Zhang et al. 2020, Bansal et al. 2021, Poursabzi-Sangdeh et al. 2021 (모두 arXiv 원문 있음), Kunkel et al. 2019 (오픈 액세스 원문이 없어 '확인 불가' 사례).
- `data/gold.csv`: **Claude가 원문을 읽고 매긴 정답 초안이다. 데모 전에 사람이 PDF와 대조해 검증해야 한다.**

```bash
python scripts/evaluate.py            # 채점: 판정 일치, 위험 오류, 페이지, 과장 탐지, 혼동표
python scripts/evaluate.py --provider all --rerun   # 키가 있는 공급자 모두 돌려 한 표로 비교
python scripts/evaluate.py --rerun    # + 캐시 없이 재실행 일치도
python scripts/evaluate.py --save     # + 데모 대비책 결과를 data/results/에 저장 (추천 포함)
python -m pytest -q                   # 단위 테스트 (가짜 모델 사용, 키 불필요)
ETA_NETWORK_TESTS=1 python -m pytest -q   # + OpenAlex·arXiv 실제 요청 테스트
```

## 배포 (Vercel)

1. Vercel 대시보드 → **Add New → Project** → GitHub 저장소 `dev-yeinchoi/eta` 가져오기
2. Framework Preset은 **Next.js** (자동 인식). Root Directory는 저장소 루트 그대로
3. **Environment Variables**: `LLM_PROVIDER`(gemini | claude | openai)와 **그 공급자의 키 하나**, `OPENALEX_EMAIL`
   | 공급자 | 키 | 모델 (선택, 기본값) |
   |---|---|---|
   | gemini | `GEMINI_API_KEY` | `GEMINI_MODEL` = gemini-3.5-flash |
   | claude | `ANTHROPIC_API_KEY` | `CLAUDE_MODEL` = claude-opus-5-5 |
   | openai | `OPENAI_API_KEY` | `OPENAI_MODEL` = gpt-6.2-astra |
4. **Deploy**. `api/index.py`는 Python 함수로 함께 배포된다 (`vercel.json`: 최대 300초, `eta/` 포함)

화면은 `/`, API 문서는 `/api/py/docs`. 키가 없어도 화면은 뜨고 '저장된 결과'는 볼 수 있다.

### 대비: Streamlit Community Cloud

Vercel이 안 될 때 https://share.streamlit.io 에서 같은 저장소로 앱을 만들고 Main file path를 `streamlit/app.py`로 한다. Secrets에 같은 키를 넣는다.

## 결정 기록

PRD에 없던 결정을 여기에 한 줄씩 남긴다.

- 데모 원고와 정답 초안은 Claude가 실제 공개 논문을 읽고 작성했다. 평가셋은 PRD의 9쌍 대신 v2 10쌍(확인 불가 1쌍 포함) + 버전 비교용 v1 2쌍이다.
- 배포는 Vercel(Next.js 화면 + Python 함수). 분석을 단계별 요청으로 나눠 함수 실행 시간 제한 안에 끝나게 했고, 서버에 파일이 남지 않으므로 버전 비교의 판정 재사용은 화면이 이전 결과를 들고 있다가 같은 문장이면 그대로 쓰는 방식이다. Streamlit 버전은 대비용으로 남겼다.
- 판정 모델은 `LLM_PROVIDER`로 Gemini, Claude, OpenAI 중에서 고른다. 프롬프트는 같고 형식 맞추기 방식만 다르다(Gemini: response_schema, Claude: 강제 도구 호출, OpenAI: json_schema). 어느 모델을 쓸지는 평가셋의 위험 오류 → 판정 일치 → 구절 첫 시도 통과율 순으로 비교해 정한다. 판정 캐시 키에 모델 이름이 들어가 공급자끼리 섞이지 않는다.
- 원문 대조는 NFKC 정규화 후 소문자 영숫자만 남겨 비교한다. 줄바꿈 하이픈, 합자, 공백 차이를 흡수하기 위해서다.
- 근거 구절이 2차 인용이면서 모델이 '지지'라고 하면 코드가 '지지 안 함'으로 바꾼다 (PRD: 2차 인용만으로는 지지 불가).
- 문장 역할 분류가 실패하면 섹션 이름과 문장 표현으로 정하는 규칙(휴리스틱)으로 대신한다.
- 추천은 시간과 비용 때문에 한 번에 주장 12개까지만 만든다.
- 근거 공백은 같은 문단 어디에도 인용이 없는 문장만 센다. 문단 끝 인용이 앞 문장들을 덮는 관행 때문이다.

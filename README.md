# ETA — Evidence Trace Assistant

내 논문 파일 하나(.pdf, .docx)를 올리면, 원고 속 인용이 지금의 주장을 원문으로 뒷받침하는지 판정하고, 근거가 약하거나 없는 주장에는 논문을 추천하는 연구 도구.

- 인용이 있으면: 인용 논문 원문을 자동으로 구해(OpenAlex → 오픈 액세스 PDF) 주장–인용 쌍마다 판정, 근거 구절, 페이지를 보여주고 추천까지 붙인다.
- 인용이 없으면: 원고의 선행연구 주장마다 추천 논문만 보여준다.

기획 문서(PRD): https://claude.ai/artifact/AeJMYYhJsSsvqnXz3vfCrK

## 실행

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # GEMINI_API_KEY, GEMINI_MODEL, OPENALEX_EMAIL 입력
streamlit run app.py
```

Python 3.11 이상. API 키는 `.env`(로컬) 또는 Streamlit Cloud의 Secrets에만 둔다.

## 구조

```text
app.py              Streamlit 화면
eta/extract.py      파일 읽기, 섹션·문장·인용·참고문헌, 문장 역할, 근거 공백
eta/fetch.py        OpenAlex 검색, 오픈 액세스 PDF 다운로드, 캐시
eta/judge.py        Gemini 판정, 원문 대조, 페이지 찾기
eta/rules.py        과장 경고 규칙, 모든 지표 계산
eta/recommend.py    검색어 생성 → OpenAlex 후보 → 순위
eta/compare.py      두 버전의 문장 짝짓기, 판정 변화
eta/pipeline.py     전체 흐름, 결과 저장/불러오기
eta/prompts.py      프롬프트
scripts/make_samples.py   데모 원고 3판본 생성
scripts/evaluate.py       평가셋 채점, 데모 결과 저장
data/samples/       데모 원고 (.docx)
data/gold.csv       평가셋 정답 초안
data/results/       저장된 결과 (데모 대비책)
```

## 데모 데이터와 평가

- `data/samples/`: 데모용 가상 연구계획서 3판본. `draft_v1`(수정 전), `draft_v2`(수정 후, C4·C8을 일부러 과장), `draft_nocite`(인용과 참고문헌을 지운 판본).
- 인용 논문: Zhang et al. 2020, Bansal et al. 2021, Poursabzi-Sangdeh et al. 2021 (모두 arXiv 원문 있음), Kunkel et al. 2019 (오픈 액세스 원문이 없어 '확인 불가' 사례).
- `data/gold.csv`: **Claude가 원문을 읽고 매긴 정답 초안이다. 데모 전에 사람이 PDF와 대조해 검증해야 한다.**

```bash
python scripts/evaluate.py            # 채점: 판정 일치, 위험 오류, 페이지, 과장 탐지, 혼동표
python scripts/evaluate.py --rerun    # + 캐시 없이 재실행 일치도
python scripts/evaluate.py --save     # + 데모 대비책 결과를 data/results/에 저장 (추천 포함)
python -m pytest -q                   # 단위 테스트 (가짜 모델 사용, 키 불필요)
ETA_NETWORK_TESTS=1 python -m pytest -q   # + OpenAlex·arXiv 실제 요청 테스트
```

## 배포 (Streamlit Community Cloud)

1. https://share.streamlit.io 에 GitHub 계정으로 로그인 → **Create app** → **Deploy a public app from GitHub**
2. Repository `dev-yeinchoi/eta`, Branch `main`, Main file path `app.py`
3. **Advanced settings → Secrets**에 아래를 붙여 넣는다.
   ```toml
   GEMINI_API_KEY = "..."
   GEMINI_MODEL = "gemini-3.5-flash"
   OPENALEX_EMAIL = "you@example.com"
   ```
4. **Deploy**. 키가 없어도 앱은 뜨고, 왼쪽 '저장된 결과'로 데모 결과를 볼 수 있다.

## 결정 기록

PRD에 없던 결정을 여기에 한 줄씩 남긴다.

- 데모 원고와 정답 초안은 Claude가 실제 공개 논문을 읽고 작성했다. 평가셋은 PRD의 9쌍 대신 v2 10쌍(확인 불가 1쌍 포함) + 버전 비교용 v1 2쌍이다.
- 기본 모델은 `gemini-3.5-flash`(2026-12 기준 안정판). `GEMINI_MODEL`로 바꿀 수 있다.
- 원문 대조는 NFKC 정규화 후 소문자 영숫자만 남겨 비교한다. 줄바꿈 하이픈, 합자, 공백 차이를 흡수하기 위해서다.
- 근거 구절이 2차 인용이면서 모델이 '지지'라고 하면 코드가 '지지 안 함'으로 바꾼다 (PRD: 2차 인용만으로는 지지 불가).
- 문장 역할 분류가 실패하면 섹션 이름과 문장 표현으로 정하는 규칙(휴리스틱)으로 대신한다.
- 추천은 시간과 비용 때문에 한 번에 주장 12개까지만 만든다.
- 근거 공백은 같은 문단 어디에도 인용이 없는 문장만 센다. 문단 끝 인용이 앞 문장들을 덮는 관행 때문이다.

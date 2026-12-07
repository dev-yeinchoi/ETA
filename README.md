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

## 결정 기록

PRD에 없던 결정을 여기에 한 줄씩 남긴다.

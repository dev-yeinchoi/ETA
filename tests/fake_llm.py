"""테스트용 가짜 모델. 프롬프트 종류를 보고 정해진 형식의 답을 돌려준다."""
import re


class FakeLLM:
    model = "fake"

    def __init__(self, verdict="support", quote_mode="real", flags=None):
        self.verdict = verdict
        self.quote_mode = quote_mode      # real | fake | fake_then_real | empty
        self.flags = flags or {}
        self.calls = 0

    def json(self, prompt, schema=None):
        self.calls += 1
        if prompt.startswith("아래는 연구 원고의 문장 목록"):
            return []                       # 역할은 휴리스틱으로
        if "영어 학술 검색어" in prompt:
            return ["explanation trust AI"]
        if "OpenAlex 검색 결과다" in prompt:
            ids = re.findall(r"openalex_id: (W\d+)", prompt)
            return [{"openalex_id": i, "why": "관련 연구", "suggested_sentence": "문장 (X, 2020)."} for i in ids[:3]] + \
                   [{"openalex_id": "W0000000", "why": "지어낸 논문", "suggested_sentence": "x"}]
        # 판정
        source = re.split(r"\[인용 논문 (?:원문|초록)\]", prompt)[-1]
        body = re.sub(r"\[\[페이지 \d+\]\]", " ", source)
        sentences = [s.strip().replace("\n", " ") for s in re.split(r"(?<=\.)\s", body) if len(s.strip()) > 60] or [body.strip()]
        real = sentences[1] if len(sentences) > 1 else sentences[0]
        mode = self.quote_mode
        if mode == "fake_then_real":
            mode = "real" if "직전 응답의 evidence_quote가" in prompt else "fake"
        quote = {"real": real, "fake": "This sentence does not appear anywhere in the source document at all.",
                 "empty": ""}[mode]
        out = dict(verdict=self.verdict, evidence_quote=quote, secondary_citation=False, claim_kind="associational",
                   claim_hedged=False, evidence_type="experiment", evidence_section="results", evidence_hedged=False,
                   generalization_gap=False, reason="이유", limitation="한계", suggested_sentence="초안 (X, 2020).")
        out.update(self.flags)
        return out

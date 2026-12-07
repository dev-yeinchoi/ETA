"""Vercel Python 함수: ETA 분석 API.

분석을 한 요청에 몰지 않고 단계별로 나눈다. 화면(Next.js)이 단계마다 요청을 보내고 진행 상황을 보여준다.
요청 하나는 길어야 Gemini 호출 두 번(판정 + 재시도)이라 함수 실행 시간 제한 안에 끝난다.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # 저장소 루트의 eta 패키지

from fastapi import FastAPI, File, HTTPException, UploadFile  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from eta.compare import compare_results  # noqa: E402
from eta.extract import ALLOWED_SUFFIXES, UnsupportedFile, extract, gap_sentences  # noqa: E402
from eta.fetch import fetch_work  # noqa: E402
from eta.judge import judge_pair, make_role_classifier  # noqa: E402
from eta.llm import DEFAULT_MODELS, KEY_ENV, available_providers, get_llm, provider_name  # noqa: E402
from eta.recommend import MIN_CLAIM_CHARS, recommend_for_claim  # noqa: E402
from eta.rules import compute_metrics, recommend_targets  # noqa: E402
from eta.schema import (ClaimRecommendations, Extracted, InTextCitation, Judgment, Reference, Result,  # noqa: E402
                        Sentence, VerdictChange, Work)

app = FastAPI(title="ETA API", docs_url="/api/py/docs", openapi_url="/api/py/openapi.json")
MAX_UPLOAD = 20 * 1024 * 1024


def _llm_or_503():
    llm = get_llm()
    if llm is None:
        raise HTTPException(503, f"{KEY_ENV[provider_name()]}가 설정되지 않았습니다. 저장된 결과만 볼 수 있습니다.")
    return llm


@app.get("/api/py/health")
def health() -> dict:
    llm = get_llm()
    p = provider_name()
    return {"llm": llm is not None, "provider": p, "model": getattr(llm, "model", None) or DEFAULT_MODELS[p],
            "available": available_providers()}


@app.post("/api/py/extract")
async def api_extract(file: UploadFile = File(...)) -> Extracted:
    name = Path(file.filename or "upload").name
    if Path(name).suffix.lower() not in ALLOWED_SUFFIXES:
        raise HTTPException(400, "PDF와 Word(.docx)만 올릴 수 있습니다.")
    data = await file.read()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(400, "파일이 너무 큽니다 (20MB 이하).")
    llm = get_llm()
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / name
        p.write_bytes(data)
        try:
            return extract(p, role_classifier=make_role_classifier(llm) if llm else None)
        except UnsupportedFile as e:
            raise HTTPException(400, str(e))


class FetchIn(BaseModel):
    reference: Reference


@app.post("/api/py/fetch")
def api_fetch(body: FetchIn) -> Work:
    return fetch_work(body.reference)


class JudgeIn(BaseModel):
    sentence: Sentence
    citation: InTextCitation
    work: Optional[Work] = None
    strictness: str = "standard"


@app.post("/api/py/judge")
def api_judge(body: JudgeIn) -> Judgment:
    return judge_pair(body.sentence, body.citation, body.work, _llm_or_503(), strictness=body.strictness)


class RecommendIn(BaseModel):
    claim_id: str
    claim_text: str
    reason_needed: str
    exclude_dois: list[str] = []


@app.post("/api/py/recommend")
def api_recommend(body: RecommendIn) -> ClaimRecommendations:
    recs = recommend_for_claim(body.claim_text, _llm_or_503(), {d.lower() for d in body.exclude_dois})
    return ClaimRecommendations(claim_id=body.claim_id, claim_text=body.claim_text,
                                reason_needed=body.reason_needed, recommendations=recs)  # type: ignore[arg-type]


class ResultIn(BaseModel):
    result: Result


@app.post("/api/py/targets")
def api_targets(body: ResultIn) -> list[dict]:
    return [{"claim_id": c, "claim_text": t, "reason_needed": r} for c, t, r in recommend_targets(body.result)
            if len(t) >= MIN_CLAIM_CHARS]


@app.post("/api/py/metrics")
def api_metrics(body: ResultIn) -> dict:
    m = compute_metrics(body.result)
    m["gaps"] = [{"id": s.id, "section": s.section, "text": s.text} for s in gap_sentences(body.result.extracted)]
    return m


class CompareIn(BaseModel):
    old: Result
    new: Result


@app.post("/api/py/compare")
def api_compare(body: CompareIn) -> list[VerdictChange]:
    return compare_results(body.old, body.new)

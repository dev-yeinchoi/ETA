"""5단계: 추천 논문. 제목·저자·연도는 OpenAlex 결과에서만 가져온다 (모델이 논문을 지어내지 못하게)."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Optional

from pydantic import BaseModel

from .fetch import abstract_from_index, get_json
from .llm import JSONModel
from .prompts import QUERY_PROMPT, RANK_PROMPT
from .judge import no_long_dash
from .rules import recommend_targets

MIN_CLAIM_CHARS = 20   # 이보다 짧은 문장(조각)에는 추천을 만들지 않는다
from .schema import ClaimRecommendations, Recommendation, Result

MAX_CLAIMS = 12          # 한 번에 추천을 만들 주장 수 상한 (시간·비용)
CANDIDATES_PER_QUERY = 8
MAX_CANDIDATES = 15

SELECT = "id,doi,title,publication_year,cited_by_count,open_access,authorships,abstract_inverted_index"


class _Pick(BaseModel):
    openalex_id: str
    why: str
    suggested_sentence: str


def _short_id(oid: str) -> str:
    return (oid or "").rsplit("/", 1)[-1]


def search_candidates(queries: list[str], exclude_dois: set[str]) -> list[dict]:
    seen: dict[str, dict] = {}
    for q in queries[:3]:
        res = get_json("/works", {"search": q, "per-page": CANDIDATES_PER_QUERY, "select": SELECT})
        for w in (res or {}).get("results", []):
            oid = _short_id(w.get("id", ""))
            doi = (w.get("doi") or "").replace("https://doi.org/", "").lower()
            if not oid or oid in seen or (doi and doi in exclude_dois) or not w.get("title"):
                continue
            seen[oid] = w
    ranked = sorted(seen.values(), key=lambda w: w.get("cited_by_count") or 0, reverse=True)
    return ranked[:MAX_CANDIDATES]


def _to_rec(w: dict, why: str, sentence: str) -> Recommendation:
    return Recommendation(
        openalex_id=_short_id(w["id"]), title=w.get("title") or "",
        authors=[a.get("author", {}).get("display_name", "") for a in w.get("authorships", [])][:6],
        year=w.get("publication_year"), cited_by_count=w.get("cited_by_count") or 0,
        open_access=bool((w.get("open_access") or {}).get("is_oa")),
        doi=(w.get("doi") or "").replace("https://doi.org/", "") or None,
        why=why, suggested_sentence=sentence,
    )


def recommend_for_claim(claim: str, llm: JSONModel, exclude_dois: set[str]) -> list[Recommendation]:
    try:
        queries = [q for q in llm.json(QUERY_PROMPT.format(claim=claim), list[str]) if isinstance(q, str)]
    except Exception:
        return []
    cands = search_candidates(queries, exclude_dois)
    if not cands:
        return []
    def mark(w: dict) -> str:
        names = [a.get("author", {}).get("display_name", "") for a in w.get("authorships", [])]
        sur = names[0].split()[-1] if names and names[0] else "?"
        return f"({sur}{' et al.' if len(names) > 2 else ''}, {w.get('publication_year')})"

    listing = "\n".join(
        f"- openalex_id: {_short_id(w['id'])} | 인용 표기: {mark(w)} | {w.get('title')} ({w.get('publication_year')}) | 피인용 {w.get('cited_by_count')}"
        f" | 초록: {abstract_from_index(w.get('abstract_inverted_index'))[:600]}"
        for w in cands
    )
    try:
        picks = [_Pick.model_validate(p) for p in llm.json(RANK_PROMPT.format(claim=claim, candidates=listing), list[_Pick])]
    except Exception:
        return []
    by_id = {_short_id(w["id"]): w for w in cands}
    recs = []
    for p in picks:
        w = by_id.get(_short_id(p.openalex_id))
        if w is not None and all(r.openalex_id != _short_id(w["id"]) for r in recs):
            recs.append(_to_rec(w, no_long_dash(p.why), no_long_dash(p.suggested_sentence)))
    return recs[:3]


def recommend_all(res: Result, llm: JSONModel, max_claims: Optional[int] = MAX_CLAIMS) -> list[ClaimRecommendations]:
    targets = [t for t in recommend_targets(res) if len(t[1]) >= MIN_CLAIM_CHARS][: max_claims or None]
    exclude = {(w.doi or "").lower() for w in res.works if w.doi}

    def run(t):
        cid, text, reason = t
        return ClaimRecommendations(claim_id=cid, claim_text=text, reason_needed=reason,  # type: ignore[arg-type]
                                    recommendations=recommend_for_claim(text, llm, exclude))

    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(run, targets))

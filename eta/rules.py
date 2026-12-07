"""과장 경고 규칙과 대시보드 지표. 숫자는 모두 여기서 코드로 계산한다 (PRD '계산 원칙')."""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .schema import LLMJudgment, Result

VERDICTS = ["support", "partial", "not_support", "unverifiable"]
VERDICT_KO = {"support": "지지", "partial": "부분 지지", "not_support": "지지 안 함", "unverifiable": "확인 불가"}
FLAG_KO = {
    "causal": "인과 과장: 주장은 인과 표현인데 근거는 비실험 연구",
    "generalization": "일반화 과장: 주장 대상이 근거의 표본·분야와 실질적으로 다름",
    "certainty": "확신 과장: 근거의 핵심 결과는 유보적인데 주장은 단정",
}
EXPERIMENTAL = {"experiment", "meta_analysis"}

MIN_CLAIMS_FOR_RATE = 5
MIN_COVERAGE_FOR_RATE = 0.5


def overclaim_flags(j: "LLMJudgment") -> list[str]:
    flags = []
    if j.claim_kind == "causal" and j.evidence_type not in EXPERIMENTAL:
        flags.append("causal")
    if j.generalization_gap:
        flags.append("generalization")
    if j.evidence_hedged and not j.claim_hedged:
        flags.append("certainty")
    return flags


def compute_metrics(res: "Result") -> dict:
    from .extract import cited_reference_keys, gap_sentences

    ex = res.extracted
    js = res.judgments
    by_claim: dict[str, list] = defaultdict(list)
    for j in js:
        by_claim[j.claim_id].append(j)

    cited_claims = [s for s in ex.sentences if s.citations]
    judgeable = [c for c in cited_claims if any(j.verdict != "unverifiable" for j in by_claim[c.id])]
    supported = [c for c in judgeable if any(j.verdict == "support" for j in by_claim[c.id])]
    n_cited, n_judge, n_sup = len(cited_claims), len(judgeable), len(supported)
    coverage = n_judge / n_cited if n_cited else 0.0
    show_rate = n_judge >= MIN_CLAIMS_FOR_RATE and coverage >= MIN_COVERAGE_FOR_RATE

    dist = Counter(j.verdict for j in js)
    works = res.works
    cited_keys = cited_reference_keys(ex)
    with_pdf = [w for w in works if w.pdf_path]

    section_dist: dict[str, Counter] = defaultdict(Counter)
    for j in js:
        section_dist[j.section][j.verdict] += 1

    sole: Counter = Counter()
    for cid, pairs in by_claim.items():
        sup = [j for j in pairs if j.verdict == "support"]
        if len(sup) == 1:
            sole[sup[0].ref_key] += 1

    gaps = gap_sentences(ex)
    need = recommend_targets(res)

    return {
        "has_citations": ex.has_citations,
        "n_cited_claims": n_cited,
        "n_judgeable_claims": n_judge,
        "n_supported_claims": n_sup,
        "support_rate": (n_sup / n_judge) if n_judge else None,
        "show_rate": show_rate,
        "coverage": coverage,
        "verdict_dist": {v: dist.get(v, 0) for v in VERDICTS},
        "n_pairs": len(js),
        "n_overclaim": sum(1 for j in js if j.overclaim_flags),
        "n_secondary": sum(1 for j in js if j.secondary_citation),
        "n_retracted": sum(1 for w in works if w.is_retracted),
        "n_gaps": len(gaps),
        "n_works": len(cited_keys),
        "n_works_with_pdf": len(with_pdf),
        "oa_rate": (len(with_pdf) / len(cited_keys)) if cited_keys else None,
        "section_dist": {k: {v: c.get(v, 0) for v in VERDICTS} for k, c in section_dist.items()},
        "sole_support": dict(sole),
        "n_recommend_needed": len(need),
        "first_try_verified_rate": _first_try_rate(js),
        "n_abstract_based": sum(1 for j in js if j.evidence_basis == "abstract"),
    }


def _first_try_rate(js) -> float | None:
    tried = [j for j in js if j.first_try_verified is not None and (j.evidence_quote or j.first_try_verified is False)]
    if not tried:
        return None
    return sum(1 for j in tried if j.first_try_verified) / len(tried)


def recommend_targets(res: "Result") -> list[tuple[str, str, str]]:
    """추천이 필요한 주장 (claim_id, claim_text, reason_needed)."""
    from .extract import gap_sentences

    ex = res.extracted
    out: list[tuple[str, str, str]] = []
    if not ex.has_citations:
        return [(s.id, s.text, "no_citation") for s in ex.sentences if s.role == "prior_work"]
    by_claim: dict[str, list] = defaultdict(list)
    for j in res.judgments:
        by_claim[j.claim_id].append(j)
    for s in ex.sentences:
        pairs = by_claim.get(s.id)
        if not pairs:
            continue
        verdicts = {j.verdict for j in pairs}
        if verdicts <= {"not_support", "unverifiable"}:
            out.append((s.id, s.text, "not_support" if "not_support" in verdicts else "unverifiable"))
    for s in gap_sentences(ex):
        out.append((s.id, s.text, "gap"))
    return out

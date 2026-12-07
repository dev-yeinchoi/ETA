"""5단계: 버전 비교. 두 버전의 주장을 같은 인용 + 문장 유사도로 짝짓고 판정 변화를 찾는다.

문장이 그대로인 쌍은 판정 캐시가 그대로 쓰이므로, 모델의 실행 간 변동이 '판정 변화'로 보이지 않는다.
"""
from __future__ import annotations

from rapidfuzz import fuzz

from .schema import Judgment, Result, VerdictChange

RANK = {"support": 2, "partial": 1, "not_support": 0}
MIN_SIMILARITY = 40


def _pairs_by_claim(js: list[Judgment]) -> dict[str, dict[str, Judgment]]:
    out: dict[str, dict[str, Judgment]] = {}
    for j in js:
        out.setdefault(j.claim_id, {})[j.ref_key] = j
    return out


def align(old: Result, new: Result) -> list[tuple[str, str]]:
    """(old_claim_id, new_claim_id) 짝. 같은 인용 집합을 가진 문장 중 가장 비슷한 것."""
    old_p, new_p = _pairs_by_claim(old.judgments), _pairs_by_claim(new.judgments)
    old_text = {s.id: s.text for s in old.extracted.sentences}
    new_text = {s.id: s.text for s in new.extracted.sentences}
    used: set[str] = set()
    out = []
    for nid, npairs in new_p.items():
        best, best_score = None, -1.0
        for oid, opairs in old_p.items():
            if oid in used or not (set(opairs) & set(npairs)):
                continue
            score = fuzz.token_set_ratio(old_text.get(oid, ""), new_text.get(nid, ""))
            if score > best_score:
                best, best_score = oid, score
        if best is not None and best_score >= MIN_SIMILARITY:
            used.add(best)
            out.append((best, nid))
    return out


def compare_results(old: Result, new: Result) -> list[VerdictChange]:
    old_p, new_p = _pairs_by_claim(old.judgments), _pairs_by_claim(new.judgments)
    changes = []
    for oid, nid in align(old, new):
        for key in set(old_p[oid]) & set(new_p[nid]):
            a, b = old_p[oid][key], new_p[nid][key]
            if a.verdict not in RANK or b.verdict not in RANK or a.verdict == b.verdict:
                continue
            changes.append(VerdictChange(
                old_claim=a.claim_text, new_claim=b.claim_text, ref_key=key,
                old_verdict=a.verdict, new_verdict=b.verdict,
                direction="down" if RANK[b.verdict] < RANK[a.verdict] else "up",
            ))
    return changes

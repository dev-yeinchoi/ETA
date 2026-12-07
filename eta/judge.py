"""3단계: 주장-인용 쌍 판정, 원문 대조, 페이지 찾기.

모델은 판정·구절·범주만 낸다. 페이지와 quote_verified는 원문 대조가, 과장 경고는 rules.py가 정한다.
"""
from __future__ import annotations

import bisect
import hashlib
import json
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Optional

from pydantic import BaseModel, ValidationError

from .extract import ref_key
from .fetch import cache_dir, ensure_pdf, load_pdf_pages
from .llm import JSONModel
from .prompts import ABSTRACT_NOTE, JUDGE_PROMPT, PROMPT_VERSION, RETRY_NOTE, ROLE_PROMPT, VERDICT_RULES
from .rules import overclaim_flags
from .schema import Extracted, InTextCitation, Judgment, LLMJudgment, Sentence, Work

MIN_QUOTE_CHARS = 20
MIN_ABSTRACT_CHARS = 300   # 이보다 짧은 초록으로는 판정하지 않는다


def no_long_dash(t: str) -> str:
    """모델이 쓴 문장에서 긴 대시를 없앤다 (원문 인용 구절에는 쓰지 않는다)."""
    t = re.sub(r"\s*[\u2014―]\s*", ", ", t or "")
    return re.sub(r"\s+\u2013\s+", ", ", t).replace("\u2013", "-")

STATUS_REASON = {
    "not_found": "참고문헌 항목을 OpenAlex에서 찾지 못했습니다.",
    "title_mismatch": "참고문헌 제목과 일치하는 논문을 찾지 못했습니다.",
    "no_oa": "오픈 액세스 원문이 없어 자동으로 구하지 못했습니다.",
    "download_failed": "무료 원문은 있지만 출판사·저장소 사이트가 자동 다운로드를 허용하지 않아 받지 못했습니다. 링크에서 직접 확인하세요.",
    "no_text": "원문 PDF에서 텍스트를 뽑지 못했습니다.",
    "no_reference": "본문 인용에 맞는 참고문헌 항목이 없습니다.",
}


# ---------- 원문 대조 ----------

def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).lower()
    return "".join(ch for ch in s if ch.isalnum())


class PageIndex:
    """페이지 텍스트를 정규화해 이어 붙이고, 위치 → 페이지 번호를 찾는다."""

    def __init__(self, pages: list[str]):
        self.starts: list[int] = []
        parts = []
        pos = 0
        for p in pages:
            n = _norm(p)
            self.starts.append(pos)
            parts.append(n)
            pos += len(n)
        self.text = "".join(parts)

    def find_page(self, quote: str) -> Optional[int]:
        q = _norm(quote)
        if len(q) < MIN_QUOTE_CHARS:
            return None
        i = self.text.find(q)
        if i < 0:
            return None
        return bisect.bisect_right(self.starts, i)  # 1부터 시작하는 페이지 번호


def source_with_page_markers(pages: list[str]) -> str:
    return "\n".join(f"[[페이지 {i}]]\n{t}" for i, t in enumerate(pages, start=1))


# ---------- 판정 ----------

def _cache_key(model: str, claim: str, work: Work, citation: InTextCitation) -> str:
    raw = "|".join([PROMPT_VERSION, model, claim, work.openalex_id or work.ref_key, citation.author, citation.year])
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def _unverifiable(claim: Sentence, cit: InTextCitation, key: str, work: Optional[Work], reason: str) -> Judgment:
    return Judgment(
        claim_id=claim.id, section=claim.section, claim_text=claim.text, citation=cit, ref_key=key,
        work_title=work.title if work else "", doi=work.doi if work else None,
        source_version=work.version if work else None, retracted=bool(work and work.is_retracted),
        verdict="unverifiable", reason=reason, abstract=work.abstract if work else "",
    )


def _ask(llm: JSONModel, prompt: str) -> Optional[LLMJudgment]:
    try:
        return LLMJudgment.model_validate(llm.json(prompt, LLMJudgment))
    except (ValidationError, ValueError, TypeError):
        return None


def judge_pair(claim: Sentence, cit: InTextCitation, work: Optional[Work], llm: JSONModel,
               use_cache: bool = True, strictness: str = "standard") -> Judgment:
    strictness = strictness if strictness in VERDICT_RULES else "standard"
    key = ref_key(cit.author, cit.year)
    if work is None:
        return _unverifiable(claim, cit, key, None, STATUS_REASON["no_reference"])
    fulltext = work.status == "ok" and bool(ensure_pdf(work))
    use_abstract = not fulltext and len(work.abstract or "") >= MIN_ABSTRACT_CHARS
    if not fulltext and not use_abstract:
        return _unverifiable(claim, cit, key, work, STATUS_REASON.get(work.status, "원문을 확보하지 못했습니다."))

    others = ", ".join(c.raw for c in claim.citations if c.raw != cit.raw) or "없음"
    cfile = cache_dir() / "judgments" / f"{_cache_key(llm.model, claim.text + '|' + others + ('|abs' if use_abstract else '') + ('|' + strictness if strictness != 'standard' else ''), work, cit)}.json"
    if use_cache and cfile.exists():
        j = Judgment.model_validate_json(cfile.read_text())
        j.claim_id, j.section = claim.id, claim.section
        return j

    pages = load_pdf_pages(work.pdf_path) if fulltext else [work.abstract]
    index = PageIndex(pages)
    surnames = [a.split()[-1] for a in work.authors if a.strip()]
    authors = (surnames[0] + (" et al." if len(surnames) > 2 else f", {surnames[1]}" if len(surnames) == 2 else "")
               if surnames else cit.author)
    base = dict(claim=claim.text, section=claim.section,
                cite_mark=cit.raw if ("(" in cit.raw or cit.raw.startswith("[")) else f"({cit.raw})",
                authors=authors, year=work.year or cit.year, title=work.title, others=others,
                source_label="인용 논문 원문" if fulltext else "인용 논문 초록",
                basis_note="" if fulltext else ABSTRACT_NOTE, verdict_rules=VERDICT_RULES[strictness],
                source=source_with_page_markers(pages) if fulltext else work.abstract)

    out = _ask(llm, JUDGE_PROMPT.format(retry_note="", **base))
    page = index.find_page(out.evidence_quote) if out and out.evidence_quote else None
    first_ok = bool(out and (page is not None or not out.evidence_quote))
    if out is None or (out.evidence_quote and page is None):
        out2 = _ask(llm, JUDGE_PROMPT.format(retry_note=RETRY_NOTE, **base))
        if out2 is not None:
            out = out2
            page = index.find_page(out.evidence_quote) if out.evidence_quote else None

    if out is None:
        return _unverifiable(claim, cit, key, work, "모델 응답을 해석하지 못했습니다.")
    if out.evidence_quote and page is None:
        j = _unverifiable(claim, cit, key, work, "모델이 낸 근거 구절이 원문에서 두 번 모두 확인되지 않았습니다.")
        j.first_try_verified = False
        _save(cfile, j)
        return j
    if use_abstract and out.verdict == "not_support" and not out.evidence_quote:
        # 초록에 없다고 본문에도 없는 것은 아니다
        j = _unverifiable(claim, cit, key, work, STATUS_REASON.get(work.status, "원문을 확보하지 못했습니다.")
                          + " 초록에서는 이 주장과 관련된 내용을 찾지 못했습니다.")
        _save(cfile, j)
        return j

    verdict = out.verdict
    reason = no_long_dash(out.reason)
    if out.secondary_citation and verdict == "support":
        verdict = "not_support"
        reason = "근거 구절이 인용 논문 자신의 결과가 아니라 다른 문헌을 다시 인용한 문장입니다. " + reason
    limitation = no_long_dash(out.limitation)
    if use_abstract:
        limitation = ("원문을 구하지 못해 초록만으로 판정했습니다. " + limitation).strip()

    j = Judgment(
        claim_id=claim.id, section=claim.section, claim_text=claim.text, citation=cit, ref_key=key,
        work_title=work.title, doi=work.doi, source_version=work.version if fulltext else None,
        retracted=work.is_retracted, verdict=verdict, evidence_basis="fulltext" if fulltext else "abstract",
        evidence_quote=out.evidence_quote, evidence_section=out.evidence_section if fulltext else "abstract",
        secondary_citation=out.secondary_citation, page=page if fulltext else None, quote_verified=page is not None,
        first_try_verified=first_ok, claim_kind=out.claim_kind, evidence_type=out.evidence_type,
        overclaim_flags=overclaim_flags(out) if verdict in ("support", "partial") else [],
        reason=reason, limitation=limitation, suggested_sentence=no_long_dash(out.suggested_sentence),
        abstract=work.abstract,
    )
    _save(cfile, j)
    return j


def _save(f, j: Judgment) -> None:
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(j.model_dump_json())


def judge_all(ex: Extracted, works: list[Work], llm: JSONModel, use_cache: bool = True,
              progress: Optional[Callable[[int, int], None]] = None, workers: int = 4,
              strictness: str = "standard") -> list[Judgment]:
    by_key = {w.ref_key: w for w in works}
    tasks = [(s, c) for s in ex.sentences for c in s.citations]
    done = 0
    results: list[Optional[Judgment]] = [None] * len(tasks)

    def run(i: int) -> None:
        s, c = tasks[i]
        results[i] = judge_pair(s, c, by_key.get(ref_key(c.author, c.year)), llm, use_cache, strictness)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for _ in pool.map(run, range(len(tasks))):
            done += 1
            if progress:
                progress(done, len(tasks))
    return [r for r in results if r is not None]


# ---------- 문장 역할 분류 ----------

class _RoleItem(BaseModel):
    sentence_id: str
    role: str


def make_role_classifier(llm: JSONModel) -> Callable[[list[Sentence]], dict[str, str]]:
    def classify(sentences: list[Sentence]) -> dict[str, str]:
        listing = "\n".join(f"{s.id}\t[{s.section}]\t{s.text}" for s in sentences)
        cfile = cache_dir() / "roles" / (hashlib.sha256((PROMPT_VERSION + llm.model + listing).encode()).hexdigest()[:32] + ".json")
        if cfile.exists():
            return json.loads(cfile.read_text())
        raw = llm.json(ROLE_PROMPT.format(sentences=listing), list[_RoleItem])
        valid = {"prior_work", "own_hypothesis", "own_method", "own_result", "other"}
        roles = {r["sentence_id"]: r["role"] for r in raw if r.get("role") in valid}
        cfile.parent.mkdir(parents=True, exist_ok=True)
        cfile.write_text(json.dumps(roles))
        return roles

    return classify

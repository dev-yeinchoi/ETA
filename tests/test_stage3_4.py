"""3-4단계 확인 기준: 스키마, 원문 대조, 재시도, 재현성, 규칙, 지표 계산."""
from pathlib import Path

import pymupdf
import pytest

from eta.judge import PageIndex, judge_pair
from eta.rules import compute_metrics, overclaim_flags
from eta.schema import (Extracted, InTextCitation, Judgment, LLMJudgment, Result, Sentence, Work)

from .fake_llm import FakeLLM

PAGE_TEXT = [
    "Abstract. We study explanations in AI-assisted decision making with two large online experiments.",
    "Results. Showing confidence scores helped participants calibrate their trust in the model across cases. "
    "However, explanations did not improve the accuracy of the human-AI team in either experiment.",
]


@pytest.fixture
def pdf(tmp_path, monkeypatch):
    monkeypatch.setenv("ETA_CACHE_DIR", str(tmp_path / "cache"))
    doc = pymupdf.open()
    for t in PAGE_TEXT:
        page = doc.new_page()
        page.insert_textbox(pymupdf.Rect(50, 50, 550, 800), t, fontsize=11)
    f = tmp_path / "paper.pdf"
    doc.save(f)
    return f


def _claim():
    cit = InTextCitation(author="Zhang", year="2020", raw="Zhang et al., 2020")
    return Sentence(id="p1-s1", section="2. 선행연구", paragraph=1, text="확신도는 신뢰 조정을 돕는다 (Zhang et al., 2020).",
                    citations=[cit], role="prior_work"), cit


def _work(pdf):
    return Work(ref_key="zhang|2020", status="ok", openalex_id="W1", title="Effect of confidence", pdf_path=str(pdf),
                version="arxiv")


def test_page_index_finds_quote_across_hyphenation_and_case():
    idx = PageIndex(["first page text here", "Showing confi-\ndence scores HELPED participants calibrate"])
    assert idx.find_page("showing confidence scores helped participants calibrate") == 2
    assert idx.find_page("not in the document at all, clearly") is None
    assert idx.find_page("short") is None


def test_judgment_schema_and_quote_verified(pdf):
    claim, cit = _claim()
    j = judge_pair(claim, cit, _work(pdf), FakeLLM())
    assert isinstance(j, Judgment)
    assert j.verdict == "support" and j.quote_verified and j.page == 2
    assert j.first_try_verified is True


def test_fake_quote_twice_becomes_unverifiable(pdf):
    claim, cit = _claim()
    j = judge_pair(claim, cit, _work(pdf), FakeLLM(quote_mode="fake"), use_cache=False)
    assert j.verdict == "unverifiable" and not j.evidence_quote


def test_fake_quote_then_real_is_retried(pdf):
    claim, cit = _claim()
    llm = FakeLLM(quote_mode="fake_then_real")
    j = judge_pair(claim, cit, _work(pdf), llm, use_cache=False)
    assert j.verdict == "support" and j.quote_verified and j.first_try_verified is False
    assert llm.calls == 2


def test_secondary_citation_cannot_support(pdf):
    claim, cit = _claim()
    j = judge_pair(claim, cit, _work(pdf), FakeLLM(flags={"secondary_citation": True}), use_cache=False)
    assert j.verdict == "not_support" and j.secondary_citation


def test_cache_makes_rerun_identical(pdf):
    claim, cit = _claim()
    llm = FakeLLM()
    a = judge_pair(claim, cit, _work(pdf), llm)
    b = judge_pair(claim, cit, _work(pdf), llm)
    assert a.model_dump() == b.model_dump() and llm.calls == 1


def test_no_pdf_is_unverifiable_with_abstract(pdf):
    claim, cit = _claim()
    w = Work(ref_key="zhang|2020", status="no_oa", abstract="초록")
    j = judge_pair(claim, cit, w, FakeLLM())
    assert j.verdict == "unverifiable" and j.abstract == "초록"


def test_overclaim_rules():
    base = dict(verdict="support", evidence_quote="q", secondary_citation=False, claim_kind="causal", claim_hedged=False,
                evidence_type="survey", evidence_section="results", evidence_hedged=True, generalization_gap=True,
                reason="", limitation="", suggested_sentence="")
    assert overclaim_flags(LLMJudgment(**base)) == ["causal", "generalization", "certainty"]
    ok = LLMJudgment(**{**base, "claim_kind": "associational", "evidence_hedged": False, "generalization_gap": False})
    assert overclaim_flags(ok) == []
    assert "causal" not in overclaim_flags(LLMJudgment(**{**base, "evidence_type": "experiment"}))


def _result(verdicts: list[tuple[str, str, str]], works=None) -> Result:
    """verdicts: (claim_id, ref_key, verdict)"""
    sents, js = {}, []
    for cid, key, v in verdicts:
        cit = InTextCitation(author=key.split("|")[0].title(), year=key.split("|")[1], raw=key)
        s = sents.setdefault(cid, Sentence(id=cid, section="2. 선행연구", paragraph=1, text=cid, role="prior_work"))
        s.citations.append(cit)
        s.paragraph_has_citation = True
        js.append(Judgment(claim_id=cid, section=s.section, claim_text=cid, citation=cit, ref_key=key, verdict=v))
    ex = Extracted(filename="t.docx", sentences=list(sents.values()), references=[])
    return Result(filename="t.docx", extracted=ex, judgments=js, works=works or [])


def test_metrics_do_not_hide_unverifiable_in_denominator():
    res = _result([("c1", "a|2020", "support"), ("c2", "b|2020", "unverifiable"), ("c3", "c|2020", "unverifiable")])
    m = compute_metrics(res)
    assert m["n_cited_claims"] == 3 and m["n_judgeable_claims"] == 1 and m["n_supported_claims"] == 1
    assert m["coverage"] == pytest.approx(1 / 3)
    assert m["show_rate"] is False                     # 5개 미만 + 범위 50% 미만 → 비율 숨김


def test_metrics_claim_level_not_pair_level():
    rows = [("c1", f"x{i}|2020", "not_support") for i in range(5)] + [("c1", "y|2020", "support")]
    rows += [(f"c{i}", "z|2020", "support") for i in range(2, 6)]
    m = compute_metrics(_result(rows))
    assert m["n_supported_claims"] == 5 and m["n_judgeable_claims"] == 5
    assert m["show_rate"] and m["support_rate"] == 1.0
    assert m["verdict_dist"]["not_support"] == 5       # 쌍 단위 분포는 따로


def test_sole_support_counts():
    m = compute_metrics(_result([("c1", "a|2020", "support"), ("c2", "a|2020", "support"), ("c2", "b|2020", "support")]))
    assert m["sole_support"] == {"a|2020": 1}


def test_abstract_based_judgment_when_no_pdf(tmp_path, monkeypatch):
    monkeypatch.setenv("ETA_CACHE_DIR", str(tmp_path / "cache"))
    claim, cit = _claim()
    abstract = ("We study explanations in AI-assisted decision making with two large online experiments. "
                "Showing confidence scores helped participants calibrate their trust in the model across cases. "
                "However, explanations did not improve the accuracy of the human-AI team in either experiment. " * 2)
    w = Work(ref_key="zhang|2020", status="download_failed", abstract=abstract, title="T")
    j = judge_pair(claim, cit, w, FakeLLM())
    assert j.evidence_basis == "abstract" and j.verdict == "support" and j.quote_verified and j.page is None
    assert j.limitation.startswith("원문을 구하지 못해 초록만으로")
    j2 = judge_pair(claim, cit, w, FakeLLM(verdict="not_support", quote_mode="empty"), use_cache=False)
    assert j2.verdict == "unverifiable"          # 초록에 없다고 지지 안 함으로 단정하지 않는다


def test_no_long_dash():
    from eta.judge import no_long_dash
    em, en = "\u2014", "\u2013"
    assert no_long_dash(f"설명은 신뢰를 높인다 {em} 다만 표본이 작다") == "설명은 신뢰를 높인다, 다만 표본이 작다"
    assert em not in no_long_dash(f"a{em}b") and en not in no_long_dash(f"pp. 1{en}5")


def test_strictness_changes_prompt_and_cache(pdf):
    claim, cit = _claim()
    seen = []

    class Spy(FakeLLM):
        def json(self, prompt, schema=None):
            seen.append(prompt)
            return super().json(prompt, schema)

    llm = Spy()
    judge_pair(claim, cit, _work(pdf), llm, strictness="standard")
    judge_pair(claim, cit, _work(pdf), llm, strictness="lenient")
    assert len(seen) == 2                                   # 기준이 다르면 캐시를 따로 쓴다
    assert "실질적 차이" in seen[0] and "핵심 방향을 뒷받침" in seen[1]

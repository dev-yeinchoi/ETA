"""1–2단계 확인 기준 (PRD 구현 지침)."""
import os
from pathlib import Path

import pytest

from eta.extract import (UnsupportedFile, cited_reference_keys, extract, find_citations, gap_sentences,
                         parse_reference, read_blocks, split_sentences)
from eta.fetch import abstract_from_index, pick_pdf_url, title_matches

SAMPLES = Path(__file__).resolve().parent.parent / "data" / "samples"


def test_rejects_other_extensions(tmp_path):
    f = tmp_path / "paper.hwp"
    f.write_text("x")
    with pytest.raises(UnsupportedFile):
        read_blocks(f)


def test_citation_patterns():
    cs = find_citations("설명은 신뢰를 높인다 (Bansal et al., 2021; Zhang & Liao, 2020).")
    assert [(c.author, c.year) for c in cs] == [("Bansal", "2021"), ("Zhang", "2020")]
    cs = find_citations("Poursabzi-Sangdeh et al. (2021)은 투명성을 다뤘다.")
    assert [(c.author, c.year) for c in cs] == [("Poursabzi-Sangdeh", "2021")]
    assert find_citations("참가자는 3,800명이었다 (N = 3800).") == []


def test_sentence_split_keeps_et_al_and_hypothesis_labels():
    s = split_sentences("H1. 설명은 수용을 높일 것이다. 선행연구가 있다 (Zhang et al., 2020). 끝.")
    assert s[0].startswith("H1. 설명은")
    assert s[1].endswith("(Zhang et al., 2020).")


def test_reference_parsing_keeps_full_title_with_question_mark():
    r = parse_reference("Bansal, G., & Weld, D. (2021). Does the whole exceed its parts? The effect of AI explanations. "
                        "In Proceedings of CHI. https://doi.org/10.1145/3411764.3445717")
    assert r.key == "bansal|2021"
    assert r.title == "Does the whole exceed its parts? The effect of AI explanations"
    assert r.doi == "10.1145/3411764.3445717"


def test_extract_sample_with_citations():
    ex = extract(SAMPLES / "draft_v2.docx")
    assert ex.has_citations
    assert set(cited_reference_keys(ex)) == {"zhang|2020", "bansal|2021", "kunkel|2019", "poursabzisangdeh|2021"}
    assert {r.key for r in ex.references} == set(cited_reference_keys(ex))
    roles = {s.id: s.role for s in ex.sentences}
    assert roles["p5-s1"] == "own_hypothesis"
    assert roles["p6-s1"] == "own_method"
    assert [s.id for s in gap_sentences(ex)] == ["p1-s1", "p1-s2"]


def test_extract_sample_without_citations():
    ex = extract(SAMPLES / "draft_nocite.docx")
    assert not ex.has_citations
    assert ex.references == []
    assert sum(1 for s in ex.sentences if s.role == "prior_work") >= 10


def test_fetch_helpers():
    assert title_matches("Manipulating and measuring model interpretability",
                         "Manipulating and Measuring Model Interpretability")
    assert not title_matches("Manipulating and measuring model interpretability", "Let me explain")
    assert abstract_from_index({"hello": [0], "world": [1]}) == "hello world"
    url, version = pick_pdf_url({"locations": [{"landing_page_url": "https://arxiv.org/abs/2001.02114v2"}]})
    assert (url, version) == ("https://arxiv.org/pdf/2001.02114", "arxiv")


@pytest.mark.skipif(os.environ.get("ETA_NETWORK_TESTS") != "1", reason="네트워크 테스트는 ETA_NETWORK_TESTS=1 일 때만")
def test_fetch_sample_references():
    from eta.fetch import fetch_all

    ex = extract(SAMPLES / "draft_v2.docx")
    works = {w.ref_key: w for w in fetch_all(ex.references, cited_reference_keys(ex))}
    for k in ["zhang|2020", "bansal|2021", "poursabzisangdeh|2021"]:
        assert works[k].status == "ok" and works[k].pdf_path and works[k].version == "arxiv"
    assert works["kunkel|2019"].status == "no_oa"

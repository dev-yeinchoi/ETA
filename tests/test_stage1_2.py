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


def test_numbered_citations_and_ranges():
    from eta.extract import ref_key
    cs = find_citations("감정 기반 추천이 늘고 있다[4, 5]. 한계가 있다[6-8].")
    assert [c.raw for c in cs] == ["[4]", "[5]", "[6]", "[7]", "[8]"]
    assert ref_key(cs[0].author, cs[0].year) == "num|4"
    assert find_citations("Huang et al.(2024)은 지적했다.")[0].author == "Huang"


def test_numbered_reference_parsing():
    r = parse_reference('[2] Y. Zhang, Q. V. Liao, and R. K. E. Bellamy, "Effect of confidence and explanation on '
                        'accuracy and trust calibration in AI-assisted decision making," in Proc. FAT*, 2020, pp. 295-305.')
    assert r.key == "num|2" and r.first_author == "Zhang" and r.year == "2020"
    assert r.title.startswith("Effect of confidence and explanation")
    r = parse_reference("[1] 홍길동, “맞춤형 AI 동향,” 한국정보과학회지, vol. 3, pp. 1-5, 2024.")
    assert r.first_author == "홍길동" and r.title == "맞춤형 AI 동향" and r.year == "2024"


def test_split_numbered_reference_list_merged_in_one_paragraph():
    from eta.extract import _split_reference_blocks
    parts = _split_reference_blocks(['[1] A, "T one," 2020. [2] B, "T two," 2021.', '[3] C, "T three," 2022.'])
    assert [p[:3] for p in parts] == ["[1]", "[2]", "[3]"]


def test_korean_sentence_split_without_spaces():
    s = split_sentences("관심이증가하고있다[1].특히음악은중요하다.")
    assert s == ["관심이증가하고있다[1].", "특히음악은중요하다."]


def test_two_column_pdf_with_headers(tmp_path):
    import pymupdf
    doc = pymupdf.open()
    for n in (1, 2):
        pg = doc.new_page(width=595, height=842)
        pg.insert_text((150, 30), "학술대회 논문집 제29권", fontname="korea", fontsize=8)
        pg.insert_text((290, 820), f"- {n} -", fontname="korea", fontsize=8)
        if n == 1:
            y = 80
            for line in ["1. 서론", "맞춤형 인공지능에 대한", "관심이 증가하고 있다[1]."]:
                pg.insert_text((40, y), line, fontname="korea", fontsize=9); y += 12
            y = 80
            for line in ["참고문헌", '[1] Y. Zhang, "Effect of', 'confidence," 2020.']:
                pg.insert_text((310, y), line, fontname="korea", fontsize=9); y += 12
    f = tmp_path / "p.pdf"
    doc.save(f)
    ex = extract(f)
    texts = [s.text for s in ex.sentences]
    assert not any("학술대회" in t or t.startswith("-") for t in texts)      # 머리말·쪽번호 제거
    assert any(t.startswith("맞춤형") and t.endswith("있다[1].") for t in texts)   # 줄을 이어 한 문장으로
    assert [r.key for r in ex.references] == ["num|1"] and ex.references[0].first_author == "Zhang"


def test_real_chicago_reference_list_and_matching():
    """실제 논문(MATA)의 참고문헌: 제목 없이 Chicago 형식으로 이어지는 40편과 본문 인용 43개."""
    import json
    from eta.extract import _looks_like_reference, match_references, ref_key
    from eta.schema import InTextCitation
    data = Path(__file__).resolve().parent / "data"
    raws = json.loads((data / "chicago_refs.json").read_text())
    assert all(_looks_like_reference(t) for t in raws)
    refs = [parse_reference(t) for t in raws]
    assert all(refs)
    by = {r.key: r for r in refs}
    assert by["braun|2006"].title == "Using Thematic Analysis in Psychology"
    assert by["depaoli|2024"].first_author == "De Paoli"
    cits = [InTextCitation(author=a, year=y, raw=r) for a, y, r in json.loads((data / "chicago_intext.json").read_text())
            if not a.startswith("#")]
    keys = {r.key for r in match_references(cits, refs)}
    assert all(ref_key(c.author, c.year) in keys for c in cits)


def test_headless_reference_list_in_docx(tmp_path):
    from docx import Document
    d = Document()
    d.add_heading("1 Introduction", level=1)
    d.add_paragraph("Thematic analysis is flexible (Braun and Clarke 2006, 2019).")
    d.add_heading("9 Appendix", level=1)
    d.add_paragraph("Prompt template [1] goes here.")
    for t in ["Braun, Virginia, and Victoria Clarke. 2006. “Using Thematic Analysis in Psychology.” QRP 3 (2): 77–101.",
              "Braun, Virginia, and Victoria Clarke. 2019. “Reflecting on Reflexive Thematic Analysis.” QRSEH 11 (4).",
              "Wang, Xuezhi, Jason Wei, et al. 2023. Self-Consistency Improves Chain of Thought Reasoning. https://arxiv.org/abs/2203.11171."]:
        d.add_paragraph(t)
    f = tmp_path / "m.docx"
    d.save(f)
    ex = extract(f)
    assert {r.key for r in ex.references} == {"braun|2006", "braun|2019", "wang|2023"}
    assert not any("Self-Consistency" in s.text for s in ex.sentences)        # 참고문헌은 본문 문장에서 빠진다
    assert [c.year for c in ex.sentences[0].citations] == ["2006", "2019"]
    assert all(not c.author.startswith("#") for s in ex.sentences for c in s.citations)  # 부록의 [1]은 인용 아님

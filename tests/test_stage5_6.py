"""5–6단계 확인 기준: 추천(지어낸 논문 제외, 이미 인용한 논문 제외), 버전 비교, 결과 저장/불러오기."""
import json

from eta import recommend
from eta.compare import compare_results
from eta.pipeline import load_result
from eta.schema import Extracted, InTextCitation, Judgment, Result, Sentence, Work

from .fake_llm import FakeLLM


def _res(claims: list[tuple[str, str, str]], works=None) -> Result:
    sents, js = [], []
    for cid, text, verdict in claims:
        cit = InTextCitation(author="Bansal", year="2021", raw="Bansal et al., 2021")
        sents.append(Sentence(id=cid, section="2. 선행연구", paragraph=1, text=text, citations=[cit], role="prior_work",
                              paragraph_has_citation=True))
        js.append(Judgment(claim_id=cid, section="2. 선행연구", claim_text=text, citation=cit, ref_key="bansal|2021",
                           verdict=verdict))
    return Result(filename="x.docx", extracted=Extracted(filename="x.docx", sentences=sents, references=[]),
                  judgments=js, works=works or [])


def test_compare_finds_only_changed_pairs():
    old = _res([("a", "설명은 수용률을 높였지만 팀 정확도는 높이지 않았다 (Bansal et al., 2021).", "support"),
                ("b", "설명은 AI 추천 수용을 늘린다 (Bansal et al., 2021).", "support")])
    new = _res([("a2", "설명은 팀 정확도를 높인다 (Bansal et al., 2021).", "not_support"),
                ("b2", "설명은 AI 추천 수용을 늘린다 (Bansal et al., 2021).", "support")])
    ch = compare_results(old, new)
    assert len(ch) == 1 and ch[0].old_verdict == "support" and ch[0].new_verdict == "not_support"
    assert ch[0].direction == "down"


def test_recommend_drops_invented_and_already_cited(monkeypatch):
    cands = [
        {"id": "https://openalex.org/W1", "title": "Real paper one", "publication_year": 2020, "cited_by_count": 50,
         "doi": "https://doi.org/10.1/a", "authorships": [], "open_access": {"is_oa": True}},
        {"id": "https://openalex.org/W2", "title": "Real paper two", "publication_year": 2019, "cited_by_count": 9,
         "doi": None, "authorships": [], "open_access": {"is_oa": False}},
    ]

    def fake_get_json(path, params=None, use_cache=True):
        return {"results": cands + [{"id": "https://openalex.org/W3", "title": "Already cited", "doi": "https://doi.org/10.9/cited"}]}

    monkeypatch.setattr(recommend, "get_json", fake_get_json)
    recs = recommend.recommend_for_claim("설명은 신뢰를 높인다", FakeLLM(), exclude_dois={"10.9/cited"})
    ids = [r.openalex_id for r in recs]
    assert "W0000000" not in ids          # 후보에 없는(지어낸) 논문은 버린다
    assert "W3" not in ids                # 이미 인용한 논문은 후보에서 뺀다
    assert set(ids) == {"W1", "W2"} and recs[0].title == "Real paper one"


def test_recommend_targets_for_doc_without_citations():
    s = [Sentence(id="p1-s1", section="1. 서론", paragraph=1, text="설명은 신뢰를 높인다.", role="prior_work"),
         Sentence(id="p2-s1", section="3. 가설", paragraph=2, text="H1. ...", role="own_hypothesis")]
    res = Result(filename="n.docx", extracted=Extracted(filename="n.docx", sentences=s, references=[]))
    from eta.rules import recommend_targets
    assert recommend_targets(res) == [("p1-s1", "설명은 신뢰를 높인다.", "no_citation")]


def test_result_roundtrip(tmp_path):
    res = _res([("a", "문장 (Bansal et al., 2021).", "partial")], works=[Work(ref_key="bansal|2021", status="no_oa")])
    res.judgments[0].user_confirmed = True
    back = load_result(res.model_dump_json())
    assert back.judgments[0].user_confirmed and back.works[0].status == "no_oa"
    f = tmp_path / "r.json"
    f.write_text(json.dumps(json.loads(res.model_dump_json())))
    assert load_result(f).filename == "x.docx"

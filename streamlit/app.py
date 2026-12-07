"""ETA — Evidence Trace Assistant (Streamlit 한 페이지). 화면 순서는 PRD '구현 지침 > 화면 순서'를 따른다."""
from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # 저장소 루트의 eta 패키지

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

load_dotenv()
for _k in ("GEMINI_API_KEY", "GEMINI_MODEL", "OPENALEX_EMAIL"):
    try:
        if not os.environ.get(_k) and _k in st.secrets:
            os.environ[_k] = str(st.secrets[_k])
    except Exception:
        pass

from eta.extract import UnsupportedFile, gap_sentences  # noqa: E402
from eta.llm import get_llm  # noqa: E402
from eta.pipeline import analyze, list_saved_results, load_result, save_result  # noqa: E402
from eta.rules import FLAG_KO, VERDICT_KO, VERDICTS, compute_metrics  # noqa: E402
from eta.schema import Result  # noqa: E402

COLORS = {"support": "#2e7d32", "partial": "#e0a000", "not_support": "#c62828", "unverifiable": "#9e9e9e"}
VERSION_KO = {"arxiv": "arXiv 판본", "publisher": "출판본", "repository": "기관 저장소 판본"}
REASON_KO = {"no_citation": "인용 없음", "not_support": "지지 안 함", "unverifiable": "확인 불가", "gap": "근거 공백"}
HAS_RECOMMEND = importlib.util.find_spec("eta.recommend") is not None

st.set_page_config(page_title="ETA — Evidence Trace Assistant", layout="wide")


# ---------------- 공통 ----------------

def set_result(res: Result) -> None:
    st.session_state["result"] = res
    st.session_state["confirmed"] = {(j.claim_id, j.ref_key) for j in res.judgments if j.user_confirmed}


def pill(verdict: str, confirmed: bool = True) -> str:
    color = COLORS[verdict]
    opacity = "1" if confirmed else "0.45"
    label = VERDICT_KO[verdict] + ("" if confirmed else " · 확인 전")
    return (f"<span style='background:{color};opacity:{opacity};color:white;padding:2px 10px;"
            f"border-radius:12px;font-size:0.85em;white-space:nowrap'>{label}</span>")


def run_analysis(main_file, prev_file, do_recommend: bool) -> Result | None:
    llm = get_llm()
    if llm is None:
        st.error("GEMINI_API_KEY가 설정되지 않았습니다. 왼쪽에서 저장된 결과를 불러오거나 키를 설정하세요.")
        return None
    bar = st.progress(0.0, text="시작하는 중")

    def progress(msg: str, frac: float) -> None:
        bar.progress(min(max(frac, 0.0), 1.0), text=msg)

    with tempfile.TemporaryDirectory() as tmp:
        try:
            previous = None
            if prev_file is not None:
                pp = Path(tmp) / prev_file.name
                pp.write_bytes(prev_file.getvalue())
                progress("이전 버전을 먼저 분석하는 중", 0.02)
                previous = analyze(pp, llm, recommend=False)
            mp = Path(tmp) / main_file.name
            mp.write_bytes(main_file.getvalue())
            res = analyze(mp, llm, progress=progress, previous=previous, recommend=do_recommend and HAS_RECOMMEND)
        except UnsupportedFile as e:
            bar.empty()
            st.error(str(e))
            return None
    save_result(res)
    bar.empty()
    return res


# ---------------- 화면 조각 ----------------

def render_lead(res: Result, m: dict) -> None:
    if not m["has_citations"]:
        n_claims = sum(1 for s in res.extracted.sentences if s.role == "prior_work")
        st.info(f"인용이 없는 원고입니다. 선행연구 주장 {n_claims}개를 찾았고, 그중 {len(res.recommendations)}개에 추천 논문을 붙였습니다.")
        return
    lead = (f"인용이 달린 주장 {m['n_cited_claims']}개 중 {m['n_judgeable_claims']}개를 원문으로 판정했고, "
            f"그중 {m['n_supported_claims']}개는 인용 하나 이상이 '지지'입니다.")
    if m["n_retracted"]:
        lead += f" **철회된 논문을 {m['n_retracted']}편 인용하고 있습니다.**"
    st.info(lead)


def render_metrics(m: dict) -> None:
    if not m["has_citations"]:
        c1, c2 = st.columns(2)
        c1.metric("근거 공백 문장", m["n_gaps"], help="서론·배경·논의의 선행연구 주장인데 같은 문단에 인용이 없는 문장")
        c2.metric("추천이 필요한 주장", m["n_recommend_needed"])
        return
    c = st.columns(6)
    if m["show_rate"] and m["support_rate"] is not None:
        c[0].metric("주장 지지율", f"{m['support_rate']:.0%}", help=f"{m['n_supported_claims']}/{m['n_judgeable_claims']} 주장")
    else:
        c[0].metric("지지된 주장", f"{m['n_supported_claims']} / {m['n_judgeable_claims']}",
                    help="판정 가능한 주장이 5개 미만이거나 검증 범위가 50% 미만이면 비율 대신 개수로 보여줍니다.")
    c[1].metric("검증 범위", f"{m['n_judgeable_claims']} / {m['n_cited_claims']}", help="원문으로 판정할 수 있었던 주장 / 인용이 달린 주장")
    c[2].metric("원문 확보", f"{m['n_works_with_pdf']} / {m['n_works']}", help="원문 PDF를 자동으로 구한 인용 논문 / 인용 논문")
    c[3].metric("과장 경고", m["n_overclaim"], help="인과 과장, 일반화 과장, 확신 과장 규칙에 걸린 쌍")
    c[4].metric("2차 인용 · 철회", f"{m['n_secondary']} · {m['n_retracted']}")
    c[5].metric("근거 공백 문장", m["n_gaps"])

    d = m["verdict_dist"]
    st.markdown(
        "판정 분포 (주장–인용 쌍 " + str(m["n_pairs"]) + "개): " +
        " ".join(f"{pill(v)} {d[v]}" for v in VERDICTS), unsafe_allow_html=True)


def render_sections(m: dict) -> None:
    """섹션마다 판정 분포를 누적 막대로 (HTML로 그려 렌더링 환경에 상관없이 보이게)."""
    if not m["section_dist"]:
        return
    rows = []
    for sec, dist in m["section_dist"].items():
        total = sum(dist.values()) or 1
        segs = "".join(
            f"<div title='{VERDICT_KO[v]} {dist[v]}' style='width:{100 * dist[v] / total:.2f}%;background:{COLORS[v]};"
            f"color:white;font-size:0.8em;text-align:center;line-height:26px;overflow:hidden'>{dist[v]}</div>"
            for v in VERDICTS if dist.get(v))
        rows.append(f"<div style='display:flex;align-items:center;gap:12px;margin:6px 0'>"
                    f"<div style='width:180px;font-size:0.9em'>{sec}</div>"
                    f"<div style='flex:1;display:flex;height:26px;border-radius:6px;overflow:hidden'>{segs}</div>"
                    f"<div style='width:60px;font-size:0.85em;color:#666'>{total}쌍</div></div>")
    legend = " ".join(pill(v) for v in VERDICTS)
    st.markdown("".join(rows) + f"<div style='margin-top:6px'>{legend}</div>", unsafe_allow_html=True)


def render_claims(res: Result) -> None:
    js = res.judgments
    pdf_urls = {w.ref_key: w.pdf_url for w in res.works}
    fc1, fc2 = st.columns([3, 1])
    picked = fc1.multiselect("판정으로 걸러 보기", [VERDICT_KO[v] for v in VERDICTS],
                             default=[VERDICT_KO[v] for v in VERDICTS])
    warn_only = fc2.checkbox("경고가 있는 것만")
    shown = [j for j in js if VERDICT_KO[j.verdict] in picked
             and (not warn_only or j.overclaim_flags or j.secondary_citation or j.retracted)]
    if not shown:
        st.caption("조건에 맞는 주장이 없습니다.")
        return
    confirmed = st.session_state.setdefault("confirmed", set())

    table = pd.DataFrame([{
        "섹션": j.section, "주장": j.claim_text[:70] + ("…" if len(j.claim_text) > 70 else ""),
        "인용": f"{j.citation.author} ({j.citation.year})", "판정": VERDICT_KO[j.verdict],
        "경고": ", ".join([f.split(" ")[0] for f in (FLAG_KO[x] for x in j.overclaim_flags)]
                          + (["2차 인용"] if j.secondary_citation else []) + (["철회"] if j.retracted else [])),
        "확인": "✓" if (j.claim_id, j.ref_key) in confirmed else "",
    } for j in shown])
    st.dataframe(table, width="stretch", hide_index=True)

    labels = [f"{j.claim_id} · {j.citation.author} ({j.citation.year}) · {VERDICT_KO[j.verdict]} · {j.claim_text[:40]}" for j in shown]
    idx = st.selectbox("자세히 볼 주장", range(len(shown)), format_func=lambda i: labels[i])
    j = shown[idx]
    key = (j.claim_id, j.ref_key)

    with st.container(border=True):
        is_conf = key in confirmed
        st.markdown(f"{pill(j.verdict, is_conf)} &nbsp; **{j.section}** · {j.claim_id}", unsafe_allow_html=True)
        st.markdown(f"**주장** — {j.claim_text}")
        meta = f"**인용** — {j.citation.raw}"
        if j.work_title:
            meta += f" → *{j.work_title}*"
        if j.doi:
            meta += f" · [DOI](https://doi.org/{j.doi})"
        st.markdown(meta)
        if j.retracted:
            st.error("이 논문은 OpenAlex에서 철회(retracted)로 표시되어 있습니다.")
        if j.evidence_quote:
            st.markdown("**근거 구절 (원문 그대로)**")
            st.markdown("> " + j.evidence_quote.replace("\n", " "))
            where = []
            if j.page:
                url = pdf_urls.get(j.ref_key)
                where.append(f"[p. {j.page}]({url}#page={j.page})" if url else f"p. {j.page}")
            if j.source_version:
                where.append(VERSION_KO.get(j.source_version, j.source_version))
            if j.evidence_section:
                where.append(f"인용 논문의 {j.evidence_section}")
            if j.quote_verified:
                where.append("원문 대조 통과 ✓")
            st.caption(" · ".join(where) + " — 페이지는 도구가 구한 판본 기준입니다.")
        warns = [FLAG_KO[f] for f in j.overclaim_flags]
        if j.secondary_citation:
            warns.append("2차 인용 (근거 문장이 인용 논문 자신의 결과가 아니라 다른 문헌을 다시 인용한 문장)")
        for w in warns:
            st.warning(w)
        if j.reason:
            st.markdown(f"**판정 이유** — {j.reason}")
        if j.limitation:
            st.markdown(f"**한계** — {j.limitation}")
        if j.suggested_sentence:
            st.markdown("**판정에 맞춘 인용문 초안**")
            st.code(j.suggested_sentence, language=None)
        if j.verdict == "unverifiable" and j.abstract:
            with st.expander("초록 (원문 대신 참고용, 판정 근거로 쓰지 않음)"):
                st.write(j.abstract)
        ck = st.checkbox("이 판정을 원문과 대조해 확인했습니다", value=is_conf, key=f"confirm-{j.claim_id}-{j.ref_key}")
        if ck and not is_conf:
            confirmed.add(key)
            j.user_confirmed = True
            st.rerun()
        if not ck and is_conf:
            confirmed.discard(key)
            j.user_confirmed = False
            st.rerun()


def render_gaps(res: Result) -> None:
    gaps = gap_sentences(res.extracted)
    if gaps:
        with st.expander(f"근거 공백 문장 {len(gaps)}개"):
            for s in gaps:
                st.markdown(f"- **{s.section}** — {s.text}")


def render_papers(res: Result, m: dict) -> None:
    if not res.works:
        return
    rows = []
    for w in res.works:
        rows.append({
            "논문": w.title or w.ref_key, "연도": w.year, "원문": "확보" if w.pdf_path else "확인 불가",
            "판본": VERSION_KO.get(w.version or "", "—"), "철회": "철회" if w.is_retracted else "",
            "단독 지지 주장 수": m["sole_support"].get(w.ref_key, 0),
            "DOI": f"https://doi.org/{w.doi}" if w.doi else "",
        })
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True,
                 column_config={"DOI": st.column_config.LinkColumn("DOI")})
    st.caption("단독 지지 주장 수: 이 논문이 유일한 '지지' 근거인 주장의 수. 이 논문이 틀리거나 빠지면 무너지는 주장들입니다.")


def render_recommendations(res: Result) -> None:
    if not res.recommendations:
        st.caption("추천이 필요한 주장이 없거나 추천을 실행하지 않았습니다.")
        return
    for cr in res.recommendations:
        with st.expander(f"[{REASON_KO[cr.reason_needed]}] {cr.claim_text[:80]}"):
            if not cr.recommendations:
                st.caption("적합한 후보를 찾지 못했습니다.")
            for r in cr.recommendations:
                link = f"https://doi.org/{r.doi}" if r.doi else f"https://openalex.org/{r.openalex_id}"
                authors = ", ".join(r.authors[:3]) + (" 외" if len(r.authors) > 3 else "")
                st.markdown(f"**[{r.title}]({link})** — {authors} ({r.year}) · 피인용 {r.cited_by_count}"
                            + (" · 오픈 액세스" if r.open_access else ""))
                if r.why:
                    st.markdown(f"추천 이유: {r.why}")
                if r.suggested_sentence:
                    st.code(r.suggested_sentence, language=None)


def render_changes(res: Result) -> None:
    if res.compared_with is None:
        return
    st.subheader("버전 비교")
    st.caption(f"이전 버전: {res.compared_with}. 문장이 그대로인 쌍은 이전 판정을 다시 씁니다.")
    if not res.changes:
        st.success("판정이 바뀐 주장–인용 쌍이 없습니다.")
        return
    down = [c for c in res.changes if c.direction == "down"]
    st.markdown(f"판정이 내려간 쌍 **{len(down)}개**, 올라간 쌍 **{len(res.changes) - len(down)}개**")
    for c in res.changes:
        with st.container(border=True):
            st.markdown(f"{pill(c.old_verdict)} → {pill(c.new_verdict)} &nbsp; `{c.ref_key}`", unsafe_allow_html=True)
            st.markdown(f"이전: {c.old_claim}")
            st.markdown(f"지금: **{c.new_claim}**")


def render(res: Result) -> None:
    m = compute_metrics(res)
    st.subheader(f"결과 — {res.filename}")
    render_lead(res, m)
    render_metrics(m)
    if m["has_citations"]:
        st.subheader("섹션별 신호등")
        render_sections(m)
        st.subheader("주장 목록")
        render_claims(res)
    render_gaps(res)
    if m["has_citations"]:
        st.subheader("인용 논문")
        render_papers(res, m)
    st.subheader("추천 논문")
    render_recommendations(res)
    render_changes(res)
    st.divider()
    st.download_button("결과 JSON 내려받기", res.model_dump_json(indent=1), file_name=f"{Path(res.filename).stem}.eta.json",
                       mime="application/json")
    if res.model:
        st.caption(f"판정 모델: {res.model}. 판정은 제안입니다. 근거 구절과 페이지를 원문과 대조해 확인하세요.")


# ---------------- 페이지 ----------------

st.title("ETA — Evidence Trace Assistant")
st.caption("내 논문 파일 하나로, 인용이 지금의 주장을 원문으로 뒷받침하는지 확인합니다.")

with st.sidebar:
    st.header("설정")
    llm_ready = bool(os.environ.get("GEMINI_API_KEY"))
    st.markdown(("✅ Gemini 키 설정됨" if llm_ready else "⚠️ Gemini 키 없음 — 저장된 결과만 볼 수 있습니다")
                + f"  \n모델: `{os.environ.get('GEMINI_MODEL') or 'gemini-3.5-flash'}`")
    st.header("저장된 결과")
    saved = list_saved_results()
    if saved:
        choice = st.selectbox("결과 선택", saved, format_func=lambda p: p.stem)
        if st.button("불러오기", width="stretch"):
            set_result(load_result(choice))
    up_json = st.file_uploader("결과 JSON 올리기", type=["json"])
    if up_json is not None and st.button("JSON 결과 보기", width="stretch"):
        set_result(load_result(up_json.getvalue().decode("utf-8")))

c1, c2 = st.columns(2)
main_file = c1.file_uploader("내 논문 파일 (.pdf, .docx)", type=["pdf", "docx"])
prev_file = c2.file_uploader("이전 버전과 비교 (선택)", type=["pdf", "docx"])
do_rec = st.checkbox("추천 논문 찾기", value=True, disabled=not HAS_RECOMMEND)
if st.button("분석 시작", type="primary", disabled=main_file is None):
    out = run_analysis(main_file, prev_file, do_rec)
    if out is not None:
        set_result(out)

if "result" in st.session_state:
    render(st.session_state["result"])
else:
    st.markdown("---")
    st.markdown("파일을 올리고 **분석 시작**을 누르세요. 인용이 있으면 판정과 추천을, 인용이 없으면 추천만 보여줍니다.")

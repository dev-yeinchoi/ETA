// 결과를 혼자 열리는 HTML 보고서 한 파일로 만든다. 분석 데이터(JSON)도 보고서 안에 함께 담는다.
import {
  FLAG_SHORT, REASON_KO, STATUS_KO, VERDICTS, VERDICT_KO, type Judgment, type Metrics, type Result, type Verdict,
} from "./types";

const COLORS: Record<Verdict, string> = { support: "#2e7d32", partial: "#c58a00", not_support: "#c62828", unverifiable: "#8a9099" };

const esc = (s: unknown) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]!));
const badge = (v: Verdict) => `<span class="b" style="background:${COLORS[v]}">${VERDICT_KO[v]}</span>`;
const noDash = (s: string) => (s || "").replace(/\s*[\u2014\u2013]\s*/g, ": ");

export function buildReport(r: Result, m: Metrics): string {
  const d = m.verdict_dist;
  const date = new Date().toLocaleString("ko-KR");
  const groups = new Map<string, Judgment[]>();
  r.judgments.forEach((j) => groups.set(j.claim_id, [...(groups.get(j.claim_id) ?? []), j]));

  const claims = [...groups.values()].map((pairs) => {
    const c = pairs[0];
    const rows = pairs.map((j) => `
      <div class="pair">
        <div class="ph">${badge(j.verdict)} <b>${esc(j.citation.raw)}</b>
          ${j.evidence_basis === "abstract" ? '<span class="o">초록 기준</span>' : ""}
          ${j.overclaim_flags.map((f) => `<span class="w">${esc(FLAG_SHORT[f] ?? f)}</span>`).join("")}
          ${j.secondary_citation ? '<span class="w">2차 인용</span>' : ""}
          ${j.user_confirmed ? '<span class="o">확인함</span>' : ""}</div>
        ${j.work_title ? `<div class="m">${j.doi ? `<a href="https://doi.org/${esc(j.doi)}">${esc(noDash(j.work_title))}</a>` : esc(noDash(j.work_title))}${j.page ? ` · ${j.page}쪽` : ""}</div>` : ""}
        ${j.evidence_quote ? `<blockquote>${esc(j.evidence_quote)}</blockquote>` : ""}
        <div class="t">${esc(j.reason)}</div>
        ${j.limitation ? `<div class="m">한계: ${esc(j.limitation)}</div>` : ""}
        ${j.suggested_sentence ? `<div class="s">문장 제안: ${esc(j.suggested_sentence)}</div>` : ""}
      </div>`).join("");
    return `<section class="claim"><div class="sec">${esc(c.section)}</div><div class="ct">${esc(c.claim_text)}</div>${rows}</section>`;
  }).join("");

  const recs = r.recommendations.filter((x) => x.recommendations.length).map((cr) => `
    <section class="claim"><div class="sec">${esc(REASON_KO[cr.reason_needed])}</div><div class="ct">${esc(cr.claim_text)}</div>
      ${cr.recommendations.map((x) => `<div class="pair"><a href="${x.doi ? `https://doi.org/${esc(x.doi)}` : `https://openalex.org/${esc(x.openalex_id)}`}"><b>${esc(noDash(x.title))}</b></a>
        <div class="m">${esc(x.authors.slice(0, 3).join(", "))}${x.authors.length > 3 ? " 외" : ""} · ${esc(x.year)} · 피인용 ${x.cited_by_count}</div>
        ${x.why ? `<div class="t">${esc(x.why)}</div>` : ""}${x.suggested_sentence ? `<div class="s">문장 제안: ${esc(x.suggested_sentence)}</div>` : ""}</div>`).join("")}
    </section>`).join("");

  const papers = r.works.map((w) => `<tr><td>${w.doi ? `<a href="https://doi.org/${esc(w.doi)}">${esc(noDash(w.title) || w.ref_key)}</a>` : esc(noDash(w.title) || w.ref_key)}</td><td>${esc(w.year ?? "")}</td><td>${esc(STATUS_KO[w.status] ?? w.status)}</td><td>${m.sole_support[w.ref_key] ?? 0}</td></tr>`).join("");

  const bar = VERDICTS.filter((v) => d[v]).map((v) => `<div style="width:${(100 * d[v]) / Math.max(m.n_pairs, 1)}%;background:${COLORS[v]}"></div>`).join("");
  const legend = VERDICTS.map((v) => `<span><i style="background:${COLORS[v]}"></i>${VERDICT_KO[v]} ${d[v]}</span>`).join("");
  const data = JSON.stringify(r).replace(/</g, "\\u003c");

  return `<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ETA 보고서: ${esc(r.filename)}</title><style>
body{font-family:"Pretendard","Apple SD Gothic Neo","Noto Sans KR",system-ui,sans-serif;color:#16191d;background:#f5f6f8;margin:0;line-height:1.6;font-size:14.5px}
main{max-width:920px;margin:0 auto;padding:32px 24px 64px}h1{font-size:22px;margin:0}h2{font-size:17px;margin:32px 0 12px}
a{color:#2453c7;text-decoration:none}.m{color:#6b7684;font-size:12.5px}.card{background:#fff;border:1px solid #e4e7eb;border-radius:12px;padding:18px;margin-top:14px}
.k{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-top:14px}.k div{background:#f1f3f6;border-radius:10px;padding:10px 12px}.k b{display:block;font-size:22px}
.bar{display:flex;height:10px;border-radius:5px;overflow:hidden;margin-top:14px;background:#f1f3f6}.lg{display:flex;gap:14px;font-size:13px;margin-top:6px}.lg i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:5px}
.claim{background:#fff;border:1px solid #e4e7eb;border-radius:12px;padding:16px;margin-bottom:10px;page-break-inside:avoid}.sec{font-size:12px;color:#6b7684}.ct{font-weight:600;margin:2px 0 6px}
.pair{border-top:1px solid #e4e7eb;padding-top:10px;margin-top:10px}.b{color:#fff;border-radius:999px;padding:1px 9px;font-size:12px;font-weight:600}
.o,.w{border:1px solid #e4e7eb;border-radius:999px;padding:0 8px;font-size:11.5px;margin-left:4px;color:#3c4450}.w{background:#fff5e0;border-color:#f3dfb5;color:#6f4700}
blockquote{margin:8px 0;padding:8px 12px;border-left:3px solid #2453c7;background:#f8f9fb;font-family:Georgia,serif}.s{background:#e9effc;border-radius:8px;padding:8px 10px;margin-top:6px}
table{width:100%;border-collapse:collapse;background:#fff;border:1px solid #e4e7eb;border-radius:12px}td,th{padding:8px 10px;border-bottom:1px solid #e4e7eb;text-align:left;font-size:13px}
@media print{body{background:#fff}.claim,.card{border-color:#ccc}}
</style></head><body><main>
<h1>ETA 인용 검증 보고서</h1><div class="m">${esc(r.filename)} · ${esc(date)} · 판정 모델 ${esc(r.model)}</div>
<div class="card">인용이 달린 주장 <b>${m.n_cited_claims}개</b> 중 <b>${m.n_judgeable_claims}개</b>를 판정했고, <b>${m.n_supported_claims}개</b>는 인용 하나 이상이 주장을 뒷받침합니다.
<div class="k"><div>지지된 주장<b>${m.n_supported_claims}/${m.n_judgeable_claims}</b></div><div>원문 확보<b>${m.n_works_with_pdf}/${m.n_works}</b></div><div>경고<b>${m.n_overclaim + m.n_secondary + m.n_retracted}</b></div><div>근거 공백<b>${m.n_gaps}</b></div></div>
<div class="bar">${bar}</div><div class="lg">${legend}</div></div>
${claims ? `<h2>인용 검증</h2>${claims}` : ""}
${recs ? `<h2>보강이 필요한 주장과 추천 논문</h2>${recs}` : ""}
${papers ? `<h2>인용 논문</h2><table><tr><th>논문</th><th>연도</th><th>원문</th><th>단독 지지</th></tr>${papers}</table>` : ""}
<p class="m" style="margin-top:28px">판정은 제안입니다. 근거 구절과 쪽수는 원문에서 확인하세요. ETA: Evidence Trace Assistant</p>
</main><script type="application/json" id="eta-data">${data}</script></body></html>`;
}

export function downloadReport(r: Result, m: Metrics) {
  const blob = new Blob([buildReport(r, m)], { type: "text/html;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = r.filename.replace(/\.[^.]+$/, "") + " ETA 보고서.html";
  a.click();
}

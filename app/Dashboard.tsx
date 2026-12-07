"use client";

import { useEffect, useMemo, useState } from "react";
import { metrics as fetchMetrics } from "@/lib/run";
import {
  FLAG_KO, REASON_KO, VERDICTS, VERDICT_KO, VERSION_KO,
  type Judgment, type Metrics, type Result, type Verdict,
} from "@/lib/types";

export function Pill({ v, confirmed = true }: { v: Verdict; confirmed?: boolean }) {
  return (
    <span className={`pill${confirmed ? "" : " unconfirmed"}`} style={{ background: `var(--${v})` }}>
      {VERDICT_KO[v]}{confirmed ? "" : " · 확인 전"}
    </span>
  );
}

function Tile({ k, v, n, title }: { k: string; v: string | number; n?: string; title?: string }) {
  return (
    <div className="tile" title={title}>
      <div className="k">{k}</div>
      <div className="v">{v}</div>
      {n ? <div className="n">{n}</div> : null}
    </div>
  );
}

const FLAG_SHORT: Record<string, string> = { causal: "인과 과장", generalization: "일반화 과장", certainty: "확신 과장" };
const pairKey = (j: Judgment) => `${j.claim_id}|${j.ref_key}`;

export default function Dashboard({ result, onChange }: { result: Result; onChange: (r: Result) => void }) {
  const [m, setM] = useState<Metrics | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [picked, setPicked] = useState<Verdict[]>([...VERDICTS]);
  const [warnOnly, setWarnOnly] = useState(false);
  const [sel, setSel] = useState<string | null>(null);

  useEffect(() => {
    setM(null);
    setErr(null);
    fetchMetrics(result).then(setM).catch((e) => setErr(String(e.message ?? e)));
    // 확인 표시만 바뀐 경우에는 지표를 다시 계산할 필요가 없다
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [result.filename, result.judgments.length, result.recommendations.length]);

  const shown = useMemo(
    () => result.judgments.filter((j) => picked.includes(j.verdict)
      && (!warnOnly || j.overclaim_flags.length > 0 || j.secondary_citation || j.retracted)),
    [result.judgments, picked, warnOnly],
  );
  const current = shown.find((j) => pairKey(j) === sel) ?? shown[0];
  const pdfUrl = new Map(result.works.map((w) => [w.ref_key, w.pdf_url]));

  function toggleConfirm(j: Judgment) {
    onChange({
      ...result,
      judgments: result.judgments.map((x) => (pairKey(x) === pairKey(j) ? { ...x, user_confirmed: !x.user_confirmed } : x)),
    });
  }

  function download() {
    const blob = new Blob([JSON.stringify(result, null, 1)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = result.filename.replace(/\.[^.]+$/, "") + ".eta.json";
    a.click();
  }

  if (err) return <div className="card"><div className="error">지표를 계산하지 못했습니다: {err}</div></div>;
  if (!m) return <div className="card muted">지표를 계산하는 중…</div>;

  const priorClaims = result.extracted.sentences.filter((s) => s.role === "prior_work").length;

  return (
    <>
      <section className="card">
        <h2>결과 — {result.filename}</h2>
        <div className="lead">
          {m.has_citations ? (
            <>
              인용이 달린 주장 {m.n_cited_claims}개 중 {m.n_judgeable_claims}개를 원문으로 판정했고, 그중{" "}
              {m.n_supported_claims}개는 인용 하나 이상이 &lsquo;지지&rsquo;입니다.
              {m.n_retracted > 0 && <b> 철회된 논문을 {m.n_retracted}편 인용하고 있습니다.</b>}
            </>
          ) : (
            <>인용이 없는 원고입니다. 선행연구 주장 {priorClaims}개를 찾았고, 그중 {result.recommendations.length}개에 추천 논문을 붙였습니다.</>
          )}
        </div>

        {m.has_citations ? (
          <>
            <div className="tiles">
              {m.show_rate && m.support_rate !== null ? (
                <Tile k="주장 지지율" v={`${Math.round(m.support_rate * 100)}%`} n={`${m.n_supported_claims}/${m.n_judgeable_claims} 주장`} />
              ) : (
                <Tile k="지지된 주장" v={`${m.n_supported_claims} / ${m.n_judgeable_claims}`} n="개수로 표시"
                  title="판정 가능한 주장이 5개 미만이거나 검증 범위가 50% 미만이면 비율 대신 개수로 보여줍니다." />
              )}
              <Tile k="검증 범위" v={`${m.n_judgeable_claims} / ${m.n_cited_claims}`} n="판정 가능 / 인용 달린 주장" />
              <Tile k="원문 확보" v={`${m.n_works_with_pdf} / ${m.n_works}`} n="원문 PDF / 인용 논문" />
              <Tile k="과장 경고" v={m.n_overclaim} n="인과·일반화·확신" />
              <Tile k="2차 인용 · 철회" v={`${m.n_secondary} · ${m.n_retracted}`} />
              <Tile k="근거 공백 문장" v={m.n_gaps} n="인용 없는 선행연구 주장" />
            </div>
            <div className="dist">
              <span className="muted small">판정 분포 (주장–인용 쌍 {m.n_pairs}개)</span>
              {VERDICTS.map((v) => <span key={v}><Pill v={v} /> {m.verdict_dist[v]}</span>)}
            </div>
          </>
        ) : (
          <div className="tiles" style={{ gridTemplateColumns: "repeat(2, 1fr)" }}>
            <Tile k="근거 공백 문장" v={m.n_gaps} />
            <Tile k="추천이 필요한 주장" v={m.n_recommend_needed} />
          </div>
        )}
      </section>

      {m.has_citations && (
        <section className="card">
          <h2>섹션별 신호등</h2>
          {Object.entries(m.section_dist).map(([sec, dist]) => {
            const total = VERDICTS.reduce((a, v) => a + (dist[v] ?? 0), 0) || 1;
            return (
              <div className="secrow" key={sec}>
                <div className="name">{sec}</div>
                <div className="bar">
                  {VERDICTS.filter((v) => dist[v]).map((v) => (
                    <div key={v} title={`${VERDICT_KO[v]} ${dist[v]}`} style={{ width: `${(100 * dist[v]) / total}%`, background: `var(--${v})` }}>{dist[v]}</div>
                  ))}
                </div>
                <div className="tot">{total}쌍</div>
              </div>
            );
          })}
        </section>
      )}

      {m.has_citations && (
        <section className="card">
          <h2>주장 목록</h2>
          <div className="filters">
            {VERDICTS.map((v) => (
              <button key={v} className={`chip${picked.includes(v) ? " on" : ""}`}
                onClick={() => setPicked(picked.includes(v) ? picked.filter((x) => x !== v) : [...picked, v])}>
                {VERDICT_KO[v]}
              </button>
            ))}
            <label className="small"><input type="checkbox" checked={warnOnly} onChange={(e) => setWarnOnly(e.target.checked)} /> 경고가 있는 것만</label>
          </div>
          <table>
            <thead><tr><th>섹션</th><th>주장</th><th>인용</th><th>판정</th><th>경고</th><th>확인</th></tr></thead>
            <tbody>
              {shown.map((j) => (
                <tr key={pairKey(j)} className={`clickable${current && pairKey(current) === pairKey(j) ? " selected" : ""}`} onClick={() => setSel(pairKey(j))}>
                  <td className="small nowrap">{j.section}</td>
                  <td>{j.claim_text.length > 72 ? j.claim_text.slice(0, 72) + "…" : j.claim_text}</td>
                  <td className="small nowrap">{j.citation.author} ({j.citation.year})</td>
                  <td><Pill v={j.verdict} confirmed={j.user_confirmed} /></td>
                  <td className="small">
                    {[...j.overclaim_flags.map((f) => FLAG_SHORT[f] ?? f),
                      ...(j.secondary_citation ? ["2차 인용"] : []), ...(j.retracted ? ["철회"] : [])].join(", ")}
                  </td>
                  <td>{j.user_confirmed ? "✓" : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {shown.length === 0 && <p className="muted">조건에 맞는 주장이 없습니다.</p>}

          {current && (
            <div className="claimcard">
              <div className="row" style={{ marginBottom: 8 }}>
                <Pill v={current.verdict} confirmed={current.user_confirmed} />
                <b>{current.section}</b><span className="muted small">{current.claim_id}</span>
              </div>
              <p><b>주장</b> — {current.claim_text}</p>
              <p>
                <b>인용</b> — {current.citation.raw}
                {current.work_title && <> → <i>{current.work_title}</i></>}
                {current.doi && <> · <a href={`https://doi.org/${current.doi}`} target="_blank" rel="noreferrer">DOI</a></>}
              </p>
              {current.retracted && <div className="err">이 논문은 OpenAlex에서 철회(retracted)로 표시되어 있습니다.</div>}
              {current.evidence_quote && (
                <>
                  <b>근거 구절 (원문 그대로)</b>
                  <div className="quote">{current.evidence_quote}</div>
                  <div className="small muted">
                    {current.page && (pdfUrl.get(current.ref_key)
                      ? <a href={`${pdfUrl.get(current.ref_key)}#page=${current.page}`} target="_blank" rel="noreferrer">p. {current.page}</a>
                      : <>p. {current.page}</>)}
                    {current.source_version && <> · {VERSION_KO[current.source_version] ?? current.source_version}</>}
                    {current.evidence_section && <> · 인용 논문의 {current.evidence_section}</>}
                    {current.quote_verified && <> · 원문 대조 통과 ✓</>}
                    {" "}— 페이지는 도구가 구한 판본 기준입니다.
                  </div>
                </>
              )}
              {current.overclaim_flags.map((f) => <div className="warn" key={f}>{FLAG_KO[f] ?? f}</div>)}
              {current.secondary_citation && <div className="warn">2차 인용 — 근거 문장이 인용 논문 자신의 결과가 아니라 다른 문헌을 다시 인용한 문장</div>}
              {current.reason && <p><b>판정 이유</b> — {current.reason}</p>}
              {current.limitation && <p><b>한계</b> — {current.limitation}</p>}
              {current.suggested_sentence && (<><b>판정에 맞춘 인용문 초안</b><div className="draft">{current.suggested_sentence}</div></>)}
              {current.verdict === "unverifiable" && current.abstract && (
                <details style={{ marginTop: 10 }}><summary>초록 (원문 대신 참고용, 판정 근거로 쓰지 않음)</summary><p>{current.abstract}</p></details>
              )}
              <label className="row" style={{ marginTop: 12 }}>
                <input type="checkbox" checked={current.user_confirmed} onChange={() => toggleConfirm(current)} />
                이 판정을 원문과 대조해 확인했습니다
              </label>
            </div>
          )}
        </section>
      )}

      {m.gaps.length > 0 && (
        <section className="card">
          <h2>근거 공백 문장 {m.gaps.length}개</h2>
          <p className="muted small">서론·배경·논의의 선행연구 주장인데 같은 문단 어디에도 인용이 없는 문장입니다.</p>
          <ul>{m.gaps.map((g) => <li key={g.id}><b>{g.section}</b> — {g.text}</li>)}</ul>
        </section>
      )}

      {result.works.length > 0 && (
        <section className="card">
          <h2>인용 논문</h2>
          <table>
            <thead><tr><th>논문</th><th>연도</th><th>원문</th><th>판본</th><th>철회</th><th>단독 지지 주장</th></tr></thead>
            <tbody>
              {result.works.map((w) => (
                <tr key={w.ref_key}>
                  <td>{w.doi ? <a href={`https://doi.org/${w.doi}`} target="_blank" rel="noreferrer">{w.title || w.ref_key}</a> : (w.title || w.ref_key)}</td>
                  <td>{w.year ?? ""}</td>
                  <td className="nowrap">{w.pdf_url && w.status === "ok" ? "확보" : "확인 불가"}</td>
                  <td className="nowrap">{w.version ? VERSION_KO[w.version] ?? w.version : "—"}</td>
                  <td>{w.is_retracted ? "철회" : ""}</td>
                  <td>{m.sole_support[w.ref_key] ?? 0}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="muted small">단독 지지 주장: 이 논문이 유일한 &lsquo;지지&rsquo; 근거인 주장의 수. 이 논문이 틀리거나 빠지면 무너지는 주장들입니다.</p>
        </section>
      )}

      <section className="card">
        <h2>추천 논문</h2>
        {result.recommendations.length === 0 && <p className="muted">추천이 필요한 주장이 없거나 추천을 실행하지 않았습니다.</p>}
        {result.recommendations.map((cr) => (
          <details key={cr.claim_id}>
            <summary>[{REASON_KO[cr.reason_needed]}] {cr.claim_text}</summary>
            {cr.recommendations.length === 0 && <p className="muted small">적합한 후보를 찾지 못했습니다.</p>}
            {cr.recommendations.map((r) => (
              <div className="rec" key={r.openalex_id}>
                <a href={r.doi ? `https://doi.org/${r.doi}` : `https://openalex.org/${r.openalex_id}`} target="_blank" rel="noreferrer"><b>{r.title}</b></a>
                <div className="small muted">
                  {r.authors.slice(0, 3).join(", ")}{r.authors.length > 3 ? " 외" : ""} ({r.year}) · 피인용 {r.cited_by_count}{r.open_access ? " · 오픈 액세스" : ""}
                </div>
                {r.why && <div className="small">추천 이유: {r.why}</div>}
                {r.suggested_sentence && <div className="draft small" style={{ marginTop: 4 }}>{r.suggested_sentence}</div>}
              </div>
            ))}
          </details>
        ))}
      </section>

      {result.compared_with && (
        <section className="card">
          <h2>버전 비교</h2>
          <p className="muted small">이전 버전: {result.compared_with}. 문장이 그대로인 쌍은 이전 판정을 다시 씁니다.</p>
          {result.changes.length === 0 ? <p>판정이 바뀐 주장–인용 쌍이 없습니다.</p> : (
            <>
              <p>판정이 내려간 쌍 <b>{result.changes.filter((c) => c.direction === "down").length}개</b>, 올라간 쌍 <b>{result.changes.filter((c) => c.direction === "up").length}개</b></p>
              {result.changes.map((c, i) => (
                <div className="change" key={i}>
                  <div className="row"><Pill v={c.old_verdict} /> → <Pill v={c.new_verdict} /> <code>{c.ref_key}</code></div>
                  <p className="small" style={{ margin: "8px 0 2px" }}>이전: {c.old_claim}</p>
                  <p style={{ margin: 0 }}><b>지금: {c.new_claim}</b></p>
                </div>
              ))}
            </>
          )}
        </section>
      )}

      <div className="row">
        <button onClick={download}>결과 JSON 내려받기</button>
        <span className="muted small">판정 모델: {result.model || "—"}. 판정은 제안입니다. 근거 구절과 페이지를 원문과 대조해 확인하세요.</span>
      </div>
    </>
  );
}

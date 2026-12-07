"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { metrics as fetchMetrics } from "@/lib/run";
import {
  FLAG_KO, FLAG_SHORT, REASON_KO, STATUS_KO, VERDICTS, VERDICT_HELP, VERDICT_KO, VERSION_KO,
  type Judgment, type Metrics, type Result, type Verdict, type Work,
} from "@/lib/types";

const SECTION_KO: Record<string, string> = {
  abstract: "초록", introduction: "서론", methods: "방법", results: "결과", discussion: "논의", other: "본문",
};
const pairKey = (j: Judgment) => `${j.claim_id}|${j.ref_key}`;
const pct = (x: number) => `${Math.round(x * 100)}%`;
const cleanTitle = (t: string) => (t || "").replace(/\s*[\u2014\u2013]\s*/g, ": ");

export function Badge({ v }: { v: Verdict }) {
  return <span className="badge" style={{ background: `var(--${v})` }} title={VERDICT_HELP[v]}>{VERDICT_KO[v]}</span>;
}
const Dot = ({ v }: { v: Verdict }) => <span className="vdot" style={{ background: `var(--${v})` }} />;

function Copy({ text }: { text: string }) {
  const [done, setDone] = useState(false);
  return (
    <button className="btn sm" onClick={() => { navigator.clipboard?.writeText(text); setDone(true); setTimeout(() => setDone(false), 1200); }}>
      {done ? "복사됨" : "복사"}
    </button>
  );
}

type Tab = "claims" | "recs" | "papers" | "changes";

export default function Dashboard({ result, onChange }: { result: Result; onChange: (r: Result) => void }) {
  const [m, setM] = useState<Metrics | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const hasCitations = result.judgments.length > 0;
  const [tab, setTab] = useState<Tab>(hasCitations ? "claims" : "recs");

  useEffect(() => {
    setM(null);
    setErr(null);
    fetchMetrics(result).then(setM).catch((e) => setErr(String(e.message ?? e)));
    // 확인 표시만 바뀐 경우에는 지표를 다시 계산하지 않는다
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [result.filename, result.judgments.length, result.recommendations.length]);

  if (err) return <div className="error">지표를 계산하지 못했습니다: {err}</div>;
  if (!m) return <div className="empty">결과를 정리하는 중입니다</div>;

  const recCount = result.recommendations.filter((r) => r.recommendations.length > 0).length;
  const tabs: { key: Tab; label: string; count?: number; show: boolean }[] = [
    { key: "claims", label: "인용 검증", count: result.judgments.length, show: hasCitations },
    { key: "recs", label: "보강이 필요한 주장", count: result.recommendations.length, show: true },
    { key: "papers", label: "인용 논문", count: result.works.length, show: result.works.length > 0 },
    { key: "changes", label: "버전 비교", count: result.changes.length, show: !!result.compared_with },
  ];

  return (
    <>
      <Summary result={result} m={m} recCount={recCount} />
      <nav className="tabs">
        {tabs.filter((t) => t.show).map((t) => (
          <button key={t.key} className={`tab${tab === t.key ? " on" : ""}`} onClick={() => setTab(t.key)}>
            {t.label}{t.count !== undefined && <span className="cnt">{t.count}</span>}
          </button>
        ))}
      </nav>
      {tab === "claims" && <ClaimsView result={result} onChange={onChange} />}
      {tab === "recs" && <RecsView result={result} />}
      {tab === "papers" && <PapersView result={result} m={m} />}
      {tab === "changes" && <ChangesView result={result} />}
    </>
  );
}

/* ---------------- 요약 ---------------- */

function Summary({ result, m, recCount }: { result: Result; m: Metrics; recCount: number }) {
  if (!m.has_citations) {
    const n = result.extracted.sentences.filter((s) => s.role === "prior_work").length;
    return (
      <section className="card">
        <p className="lead">인용이 없는 원고입니다. 선행연구 주장 <b>{n}개</b>를 찾았고, <b>{recCount}개</b>에 근거가 될 만한 논문을 추천했습니다.</p>
      </section>
    );
  }
  const d = m.verdict_dist;
  const needCheck = d.partial + d.not_support;
  const abs = m.n_abstract_based ?? 0;
  const warnTotal = m.n_overclaim + m.n_secondary + m.n_retracted;
  return (
    <section className="card">
      <p className="lead">
        인용이 달린 주장 <b>{m.n_cited_claims}개</b> 중 <b>{m.n_judgeable_claims}개</b>를 판정했고,{" "}
        <b>{m.n_supported_claims}개</b>는 인용 하나 이상이 주장을 뒷받침합니다.
        {needCheck > 0 && <> 다시 볼 인용은 <b>{needCheck}쌍</b>입니다.</>}
        {m.n_retracted > 0 && <> <b style={{ color: "var(--not_support)" }}>철회된 논문을 {m.n_retracted}편 인용하고 있습니다.</b></>}
      </p>
      <div className="kpis">
        <div className="kpi" title="판정할 수 있었던 주장 중 인용 하나 이상이 '지지'인 주장">
          <div className="k">지지된 주장</div>
          <div className="v">{m.show_rate && m.support_rate !== null ? pct(m.support_rate) : `${m.n_supported_claims}/${m.n_judgeable_claims}`}</div>
          <div className="n">{m.show_rate ? `${m.n_supported_claims}/${m.n_judgeable_claims} 주장` : "판정 가능한 주장이 적어 개수로 표시"}</div>
        </div>
        <div className="kpi" title="원문이나 초록으로 판정할 수 있었던 주장 / 인용이 달린 주장">
          <div className="k">검증 범위</div>
          <div className="v">{m.n_judgeable_claims}/{m.n_cited_claims}</div>
          <div className="n">{abs > 0 ? `초록 기준 판정 ${abs}쌍 포함` : "원문 대조 기준"}</div>
        </div>
        <div className="kpi" title="원문 PDF를 자동으로 구한 인용 논문">
          <div className="k">원문 확보</div>
          <div className="v">{m.n_works_with_pdf}/{m.n_works}</div>
          <div className="n">인용 논문</div>
        </div>
        <div className="kpi" title="과장, 2차 인용, 철회 경고가 걸린 주장-인용 쌍">
          <div className="k">경고</div>
          <div className="v">{warnTotal}</div>
          <div className="n">과장 {m.n_overclaim} · 2차 인용 {m.n_secondary} · 철회 {m.n_retracted}</div>
        </div>
        <div className="kpi" title="서론·배경·논의의 선행연구 주장인데 같은 문단에 인용이 없는 문장">
          <div className="k">근거 공백</div>
          <div className="v">{m.n_gaps}</div>
          <div className="n">인용 없는 선행연구 주장</div>
        </div>
      </div>
      <div className="distbar">
        {VERDICTS.filter((v) => d[v]).map((v) => (
          <div key={v} title={`${VERDICT_KO[v]} ${d[v]}`} style={{ width: `${(100 * d[v]) / m.n_pairs}%`, background: `var(--${v})` }} />
        ))}
      </div>
      <div className="legend">
        {VERDICTS.map((v) => <span key={v} title={VERDICT_HELP[v]}><i style={{ background: `var(--${v})` }} />{VERDICT_KO[v]} {d[v]}</span>)}
        <span style={{ marginLeft: "auto", color: "var(--muted)" }}>주장-인용 {m.n_pairs}쌍</span>
      </div>
    </section>
  );
}

/* ---------------- 인용 검증 ---------------- */

type ClaimGroup = { id: string; section: string; text: string; pairs: Judgment[] };

function ClaimsView({ result, onChange }: { result: Result; onChange: (r: Result) => void }) {
  const [picked, setPicked] = useState<Verdict[]>([...VERDICTS]);
  const [warnOnly, setWarnOnly] = useState(false);
  const [todoOnly, setTodoOnly] = useState(false);
  const [sel, setSel] = useState<string | null>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const works = useMemo(() => new Map(result.works.map((w) => [w.ref_key, w])), [result.works]);

  const counts = useMemo(() => {
    const c: Record<Verdict, number> = { support: 0, partial: 0, not_support: 0, unverifiable: 0 };
    result.judgments.forEach((j) => c[j.verdict]++);
    return c;
  }, [result.judgments]);

  const pairOk = (j: Judgment) => picked.includes(j.verdict)
    && (!warnOnly || j.overclaim_flags.length > 0 || j.secondary_citation || j.retracted)
    && (!todoOnly || !j.user_confirmed);

  const groups: ClaimGroup[] = useMemo(() => {
    const map = new Map<string, ClaimGroup>();
    for (const j of result.judgments) {
      if (!map.has(j.claim_id)) map.set(j.claim_id, { id: j.claim_id, section: j.section, text: j.claim_text, pairs: [] });
      map.get(j.claim_id)!.pairs.push(j);
    }
    return [...map.values()].filter((g) => g.pairs.some(pairOk));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [result.judgments, picked, warnOnly, todoOnly]);

  const flat = groups.flatMap((g) => g.pairs.filter(pairOk));
  // 처음에는 판정이 나온 첫 쌍을 보여준다 (확인 불가보다 볼 내용이 많다)
  const current = flat.find((j) => pairKey(j) === sel) ?? flat.find((j) => j.verdict !== "unverifiable") ?? flat[0];
  const idx = current ? flat.indexOf(current) : -1;

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const t = e.target as HTMLElement;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA")) return;
      if (e.key === "ArrowDown" || e.key === "j") { e.preventDefault(); if (idx < flat.length - 1) setSel(pairKey(flat[idx + 1])); }
      if (e.key === "ArrowUp" || e.key === "k") { e.preventDefault(); if (idx > 0) setSel(pairKey(flat[idx - 1])); }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  useEffect(() => {
    if (!current) return;
    listRef.current?.querySelector(`[data-claim="${CSS.escape(current.claim_id)}"]`)?.scrollIntoView({ block: "nearest" });
  }, [current?.claim_id]); // eslint-disable-line react-hooks/exhaustive-deps

  function toggleConfirm(j: Judgment) {
    onChange({ ...result, judgments: result.judgments.map((x) => (pairKey(x) === pairKey(j) ? { ...x, user_confirmed: !x.user_confirmed } : x)) });
  }
  const toggleVerdict = (v: Verdict) =>
    setPicked(picked.length === VERDICTS.length ? [v] : picked.includes(v) ? (picked.length === 1 ? [...VERDICTS] : picked.filter((x) => x !== v)) : [...picked, v]);

  return (
    <div className="md">
      <div>
        <div className="filters">
          <button className={`fchip${picked.length === VERDICTS.length ? " on" : ""}`} onClick={() => setPicked([...VERDICTS])}>전체</button>
          {VERDICTS.map((v) => (
            <button key={v} className={`fchip${picked.length !== VERDICTS.length && picked.includes(v) ? " on" : ""}`} onClick={() => toggleVerdict(v)} title={VERDICT_HELP[v]}>
              <Dot v={v} />{VERDICT_KO[v]}<span className="c">{counts[v]}</span>
            </button>
          ))}
          <button className={`fchip${warnOnly ? " on" : ""}`} onClick={() => setWarnOnly(!warnOnly)}>경고만</button>
          <button className={`fchip${todoOnly ? " on" : ""}`} onClick={() => setTodoOnly(!todoOnly)}>확인 안 한 것만</button>
        </div>
        <div className="list" ref={listRef}>
          {groups.length === 0 && <div className="empty">조건에 맞는 주장이 없습니다.</div>}
          {groups.map((g) => (
            <div key={g.id} data-claim={g.id} role="button" tabIndex={0}
              className={`item${current && current.claim_id === g.id ? " sel" : ""}`}
              onClick={() => setSel(pairKey(g.pairs.find(pairOk) ?? g.pairs[0]))}>
              <div className="sec">{g.section}</div>
              <div className="txt">{g.text}</div>
              <div className="cits">
                {g.pairs.map((j) => (
                  <button key={j.ref_key} className={`cit${current && pairKey(current) === pairKey(j) ? " sel" : ""}`}
                    onClick={(e) => { e.stopPropagation(); setSel(pairKey(j)); }} title={VERDICT_KO[j.verdict]}>
                    <Dot v={j.verdict} />{j.citation.raw}{j.user_confirmed && <span className="ok">✓</span>}
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>

      {current ? (
        <Detail j={current} work={works.get(current.ref_key)} siblings={result.judgments.filter((x) => x.claim_id === current.claim_id)}
          pos={`${idx + 1} / ${flat.length}`} onPrev={idx > 0 ? () => setSel(pairKey(flat[idx - 1])) : undefined}
          onNext={idx < flat.length - 1 ? () => setSel(pairKey(flat[idx + 1])) : undefined}
          onPick={(k) => setSel(k)} onConfirm={() => toggleConfirm(current)} />
      ) : <div className="card empty">왼쪽에서 주장을 고르세요.</div>}
    </div>
  );
}

function Detail({ j, work, siblings, pos, onPrev, onNext, onPick, onConfirm }: {
  j: Judgment; work?: Work; siblings: Judgment[]; pos: string;
  onPrev?: () => void; onNext?: () => void; onPick: (k: string) => void; onConfirm: () => void;
}) {
  const pdf = work?.pdf_url;
  const year = work?.year;
  const basis = j.evidence_basis;
  return (
    <aside className="card detail">
      <div className="head">
        <Badge v={j.verdict} />
        {basis === "fulltext" && <span className="badge outline">원문 대조</span>}
        {basis === "abstract" && <span className="badge outline" title="원문을 구하지 못해 초록만으로 판정했습니다">초록 기준</span>}
        <label className="confirm"><input type="checkbox" checked={j.user_confirmed} onChange={onConfirm} />확인함</label>
        <div className="nav">
          <button className="btn sm" disabled={!onPrev} onClick={onPrev} aria-label="이전">↑</button>
          <button className="btn sm" disabled={!onNext} onClick={onNext} aria-label="다음">↓</button>
          <span>{pos}</span>
        </div>
      </div>

      <div className="claim">{j.claim_text}</div>
      <div className="sec">{j.section}</div>
      {siblings.length > 1 && (
        <div className="citswitch">
          {siblings.map((s) => (
            <button key={s.ref_key} className={`cit${s.ref_key === j.ref_key ? " sel" : ""}`} onClick={() => onPick(pairKey(s))}>
              <Dot v={s.verdict} />{s.citation.raw}
            </button>
          ))}
        </div>
      )}

      <div className="block">
        <h4>인용 논문 {j.citation.raw}</h4>
        {j.work_title || work?.title ? (
          <div className="paper">
            {j.doi ? <a href={`https://doi.org/${j.doi}`} target="_blank" rel="noreferrer">{cleanTitle(j.work_title || work?.title || "")}</a> : cleanTitle(j.work_title || work?.title || "")}
          </div>
        ) : <div className="meta">참고문헌에서 이 논문을 찾지 못했습니다.</div>}
        <div className="meta">
          {[year, j.source_version ? VERSION_KO[j.source_version] : null, work ? STATUS_KO[work.status] : null].filter(Boolean).join(" · ")}
          {pdf && <> · <a href={j.page ? `${pdf}#page=${j.page}` : pdf} target="_blank" rel="noreferrer">PDF{j.page ? ` ${j.page}쪽` : ""} 열기</a></>}
        </div>
        {j.retracted && <div className="err">이 논문은 철회(retracted)된 논문입니다.</div>}
      </div>

      {j.verdict === "unverifiable" ? (
        <div className="block">
          <h4>판정하지 않은 이유</h4>
          <div className="note">{j.reason}</div>
          {j.abstract && (
            <details style={{ marginTop: 10 }}>
              <summary className="meta" style={{ cursor: "pointer" }}>초록 보기</summary>
              <p style={{ fontSize: 13.5 }}>{j.abstract}</p>
            </details>
          )}
        </div>
      ) : (
        <>
          {j.evidence_quote && (
            <div className="block">
              <h4>근거 구절</h4>
              <div className="quote">{j.evidence_quote}</div>
              <div className="meta">
                {[j.page ? `${j.page}쪽` : null, j.evidence_section ? `${SECTION_KO[j.evidence_section] ?? j.evidence_section}에서` : null,
                  j.quote_verified ? (basis === "abstract" ? "초록과 글자 그대로 일치" : "원문과 글자 그대로 일치") : null].filter(Boolean).join(" · ")}
              </div>
            </div>
          )}
          {(j.overclaim_flags.length > 0 || j.secondary_citation) && (
            <div className="block">
              <h4>경고</h4>
              {j.overclaim_flags.map((f) => <div className="warn" key={f}>{FLAG_KO[f] ?? f}</div>)}
              {j.secondary_citation && <div className="warn">2차 인용: 근거 문장이 이 논문의 결과가 아니라 이 논문이 다른 문헌을 다시 인용한 문장입니다.</div>}
            </div>
          )}
          <div className="block">
            <h4>판정 이유</h4>
            <div>{j.reason}</div>
            {j.limitation && <div className="meta" style={{ marginTop: 6 }}>한계: {j.limitation}</div>}
          </div>
          {j.suggested_sentence && (
            <div className="block">
              <h4>판정에 맞춘 문장 제안</h4>
              <div className="draft"><span>{j.suggested_sentence}</span><Copy text={j.suggested_sentence} /></div>
            </div>
          )}
        </>
      )}
      <div className="meta" style={{ marginTop: 16 }}>
        판정은 제안입니다. 근거 구절과 쪽수를 원문에서 확인한 뒤 &lsquo;확인함&rsquo;을 눌러 주세요. <span className="kbd">↑</span> <span className="kbd">↓</span> 로 이동할 수 있어요.
      </div>
    </aside>
  );
}

/* ---------------- 보강이 필요한 주장 ---------------- */

const REASON_ORDER = { not_support: 0, unverifiable: 1, gap: 2, no_citation: 3 } as const;

function RecsView({ result }: { result: Result }) {
  const rows = [...result.recommendations].sort((a, b) => REASON_ORDER[a.reason_needed] - REASON_ORDER[b.reason_needed]);
  const [open, setOpen] = useState<string | null>(rows.find((r) => r.recommendations.length)?.claim_id ?? null);
  if (rows.length === 0) return <div className="card empty">보강이 필요한 주장이 없거나 추천을 실행하지 않았습니다.</div>;
  return (
    <div>
      <p className="sectionnote">근거가 없거나 판정이 &lsquo;지지 안 함&rsquo;, &lsquo;확인 불가&rsquo;인 주장입니다. 추천 논문은 OpenAlex에 실제로 있는 논문만 보여줍니다.</p>
      {rows.map((cr) => {
        const isOpen = open === cr.claim_id;
        return (
          <div className="recrow" key={cr.claim_id}>
            <button onClick={() => setOpen(isOpen ? null : cr.claim_id)}>
              <span className="badge outline">{REASON_KO[cr.reason_needed]}</span>
              <span className="rtext">{cr.claim_text}</span>
              <span className="rcount">{cr.recommendations.length ? `추천 ${cr.recommendations.length}편` : "추천 없음"} {isOpen ? "▴" : "▾"}</span>
            </button>
            {isOpen && (
              <div className="body">
                {cr.recommendations.length === 0 && <div className="meta">근거로 쓸 만한 논문을 찾지 못했습니다.</div>}
                {cr.recommendations.map((r) => (
                  <div className="rec" key={r.openalex_id}>
                    <a className="paper" href={r.doi ? `https://doi.org/${r.doi}` : `https://openalex.org/${r.openalex_id}`} target="_blank" rel="noreferrer">{cleanTitle(r.title)}</a>
                    <div className="meta">
                      {r.authors.slice(0, 3).join(", ")}{r.authors.length > 3 ? " 외" : ""} · {r.year} · 피인용 {r.cited_by_count}{r.open_access ? " · 무료 원문" : ""}
                    </div>
                    {r.why && <div className="why">{r.why}</div>}
                    {r.suggested_sentence && <div className="draft"><span>{r.suggested_sentence}</span><Copy text={r.suggested_sentence} /></div>}
                  </div>
                ))}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

/* ---------------- 인용 논문 ---------------- */

function PapersView({ result, m }: { result: Result; m: Metrics }) {
  const used = new Map<string, Judgment[]>();
  result.judgments.forEach((j) => used.set(j.ref_key, [...(used.get(j.ref_key) ?? []), j]));
  const order = (w: Work) => (w.status === "ok" ? 0 : w.status === "download_failed" ? 1 : w.status === "no_oa" ? 2 : 3);
  const works = [...result.works].sort((a, b) => order(a) - order(b));
  return (
    <div className="card" style={{ padding: 0, overflowX: "auto" }}>
      <table>
        <thead><tr><th>논문</th><th>연도</th><th>원문</th><th>인용된 주장</th><th title="이 논문이 유일한 '지지' 근거인 주장 수">단독 지지</th></tr></thead>
        <tbody>
          {works.map((w) => {
            const js = used.get(w.ref_key) ?? [];
            const title = cleanTitle(w.title) || w.ref_key;
            return (
              <tr key={w.ref_key}>
                <td>
                  {w.doi ? <a href={`https://doi.org/${w.doi}`} target="_blank" rel="noreferrer">{title}</a> : title}
                  {w.is_retracted && <span className="badge" style={{ background: "var(--not_support)", marginLeft: 6 }}>철회</span>}
                </td>
                <td className="nowrap">{w.year ?? ""}</td>
                <td className="nowrap">
                  <span className="badge outline">{STATUS_KO[w.status] ?? w.status}</span>
                  {w.pdf_url && <> <a href={w.pdf_url} target="_blank" rel="noreferrer" className="meta">PDF</a></>}
                </td>
                <td className="nowrap">{js.map((j) => <Dot key={j.claim_id} v={j.verdict} />).reduce<React.ReactNode[]>((a, x, i) => (i ? [...a, " ", x] : [x]), [])} {js.length}</td>
                <td className="num">{m.sole_support[w.ref_key] ?? 0}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

/* ---------------- 버전 비교 ---------------- */

function ChangesView({ result }: { result: Result }) {
  if (result.changes.length === 0) return <div className="card empty">이전 버전 {result.compared_with}과 비교해 판정이 바뀐 인용이 없습니다.</div>;
  const down = result.changes.filter((c) => c.direction === "down").length;
  return (
    <div>
      <p className="sectionnote">이전 버전 {result.compared_with}과 비교했습니다. 판정이 내려간 쌍 {down}개, 올라간 쌍 {result.changes.length - down}개. 문장이 그대로인 쌍은 이전 판정을 다시 씁니다.</p>
      {result.changes.map((c, i) => (
        <div className="change" key={i}>
          <div style={{ display: "flex", gap: 8, alignItems: "center" }}><Badge v={c.old_verdict} /> → <Badge v={c.new_verdict} /></div>
          <div className="old" style={{ marginTop: 10 }}>{c.old_claim}</div>
          <div className="new">{c.new_claim}</div>
        </div>
      ))}
    </div>
  );
}

"use client";

import { useEffect, useRef, useState, type DragEvent } from "react";
import Dashboard, { Badge } from "./Dashboard";
import { deleteHistory, listHistory, loadHistory, saveHistory, type HistoryItem } from "@/lib/history";
import { downloadReport } from "@/lib/report";
import { analyze, health, metrics, type FeedEvent, type Health, type Step } from "@/lib/run";
import { STATUS_KO, VERDICTS, VERDICT_KO, type Result, type Verdict } from "@/lib/types";

const STEPS: { key: Step; label: string }[] = [
  { key: "extract", label: "원고 읽기" },
  { key: "fetch", label: "인용 논문 원문 찾기" },
  { key: "judge", label: "주장과 근거 대조" },
  { key: "recommend", label: "보강할 논문 찾기" },
];
const ACCEPT = ".pdf,.docx";
type View = "home" | "history" | "result";

const okFile = (f: File | undefined | null): f is File => !!f && /\.(pdf|docx)$/i.test(f.name);

function DropZone({ file, onFile }: { file: File | null; onFile: (f: File) => void }) {
  const [over, setOver] = useState(false);
  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    const f = e.dataTransfer.files?.[0];
    if (okFile(f)) onFile(f);
  };
  return (
    <label className={`drop${over ? " over" : ""}${file ? " has" : ""}`}
      onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={onDrop}>
      <div className="ic">{file ? "📄" : "⬆"}</div>
      <div className="t">{file ? file.name : "논문 파일을 끌어다 놓거나 클릭해서 고르세요"}</div>
      <div className="s">{file ? "다른 파일로 바꾸려면 클릭하세요" : "PDF 또는 Word(.docx)"}</div>
      <input type="file" accept={ACCEPT} onChange={(e) => { const f = e.target.files?.[0]; if (okFile(f)) onFile(f); }} />
    </label>
  );
}

type FeedItem = FeedEvent & { n: number };

function LiveFeed({ items }: { items: FeedItem[] }) {
  const js = items.filter((e): e is Extract<FeedItem, { kind: "judgment" }> => e.kind === "judgment");
  const ws = items.filter((e): e is Extract<FeedItem, { kind: "work" }> => e.kind === "work");
  const counts: Record<Verdict, number> = { support: 0, partial: 0, not_support: 0, unverifiable: 0 };
  js.forEach((e) => counts[e.judgment.verdict]++);
  const recent = [...items].reverse().slice(0, 6);
  const withPdf = ws.filter((e) => e.work.status === "ok").length;
  return (
    <div className="feed">
      <div className="feed-tally">
        {js.length > 0 ? (
          <>
            <div className="distbar" style={{ marginTop: 0 }}>
              {VERDICTS.filter((v) => counts[v]).map((v) => (
                <div key={v} style={{ width: `${(100 * counts[v]) / js.length}%`, background: `var(--${v})` }} />
              ))}
            </div>
            <div className="legend">
              {VERDICTS.map((v) => <span key={v}><i style={{ background: `var(--${v})` }} />{VERDICT_KO[v]} <b>{counts[v]}</b></span>)}
            </div>
          </>
        ) : (
          <div className="meta" style={{ marginTop: 0 }}>원문을 찾은 논문 <b>{withPdf}</b> / {ws.length}편</div>
        )}
      </div>
      <ul className="feed-list">
        {recent.map((e) => e.kind === "judgment" ? (
          <li key={e.n} className="feed-item">
            <div className="fh"><Badge v={e.judgment.verdict} /><span className="cit">{e.judgment.citation.raw}</span></div>
            <div className="fc">{e.judgment.claim_text}</div>
            {e.judgment.evidence_quote && <div className="fq">&ldquo;{e.judgment.evidence_quote}&rdquo;{e.judgment.page ? <span className="meta"> {e.judgment.page}쪽</span> : null}</div>}
          </li>
        ) : (
          <li key={e.n} className="feed-item work">
            <span className={`badge outline${e.work.status === "ok" ? " good" : ""}`}>{STATUS_KO[e.work.status] ?? e.work.status}</span>
            <span className="fw">{(e.work.title || e.work.ref_key).replace(/\s*[\u2014\u2013]\s*/g, ": ")}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

const fmtDate = (iso: string) => new Date(iso).toLocaleString("ko-KR", { month: "long", day: "numeric", hour: "2-digit", minute: "2-digit" });

export default function Home() {
  const [view, setView] = useState<View>("home");
  const [file, setFile] = useState<File | null>(null);
  const [recommend, setRecommend] = useState(true);
  const [running, setRunning] = useState(false);
  const [stage, setStage] = useState<{ step: Step; text: string; frac: number } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<Result | null>(null);
  const [historyId, setHistoryId] = useState<string | null>(null);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [api, setApi] = useState<Health | null | undefined>(undefined);
  const [busyReport, setBusyReport] = useState(false);
  const [feed, setFeed] = useState<FeedItem[]>([]);
  const skipSave = useRef(false);

  useEffect(() => { health().then(setApi); setHistory(listHistory()); }, []);
  useEffect(() => {
    // 개발 중 화면 확인용: 저장한 결과를 바로 띄운다 (배포 빌드에는 들어가지 않음)
    if (process.env.NODE_ENV === "development") {
      (window as unknown as { __etaLoad: (r: Result) => void }).__etaLoad = (r) => {
        const id = saveHistory(r);
        skipSave.current = true;
        setHistoryId(id);
        setResult(r);
        setHistory(listHistory());
        setView("result");
      };
    }
  }, []);
  // 확인 표시처럼 결과가 바뀌면 기록에도 반영한다
  useEffect(() => {
    if (!result || !historyId) return;
    if (skipSave.current) { skipSave.current = false; return; }
    saveHistory(result, historyId);
  }, [result, historyId]);

  async function run() {
    if (!file) return;
    setRunning(true);
    setError(null);
    setFeed([]);
    let n = 0;
    const onFeed = (e: FeedEvent) => { const item = { ...e, n: n++ }; setFeed((f) => [...f, item]); };
    try {
      const res = await analyze(file, { recommend, onFeed }, (t, d, n, s) => setStage({ step: s ?? "extract", text: t, frac: n ? d / n : 0 }));
      const id = saveHistory(res);
      skipSave.current = true;
      setHistoryId(id);
      setResult(res);
      setHistory(listHistory());
      setView("result");
      window.scrollTo({ top: 0 });
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setRunning(false);
      setStage(null);
    }
  }

  function newAnalysis() {
    setResult(null);
    setHistoryId(null);
    setFile(null);
    setError(null);
    setView("home");
  }

  function openHistory(id: string) {
    const r = loadHistory(id);
    if (!r) { setError("이 기록을 불러오지 못했습니다."); return; }
    skipSave.current = true;
    setHistoryId(id);
    setResult(r);
    setView("result");
    window.scrollTo({ top: 0 });
  }

  async function report() {
    if (!result) return;
    setBusyReport(true);
    try { downloadReport(result, await metrics(result)); } catch (e) { setError((e as Error).message); } finally { setBusyReport(false); }
  }

  const status = api === undefined ? null : api === null
    ? <span className="chip-status bad">분석 서버 연결 안 됨</span>
    : api.llm ? <span className="chip-status">판정 모델 {api.model}</span>
      : <span className="chip-status bad">{api.provider} API 키 없음</span>;
  const steps = STEPS.filter((s) => recommend || s.key !== "recommend");
  const stepIndex = stage ? steps.findIndex((s) => s.key === stage.step) : -1;

  return (
    <>
      <div className="topbar">
        <div className="in">
          <button className="brand linkish" onClick={() => { if (!running) setView(result ? "result" : "home"); }}>
            ETA<small>내 논문의 인용이 주장을 뒷받침하는지 확인합니다</small>
          </button>
          <div className="file">
            {view === "result" && result && <span className="fname" title={result.filename}>{result.filename}</span>}
            {view === "result" && result && <button className="btn sm" onClick={report} disabled={busyReport}>{busyReport ? "만드는 중" : "보고서 내려받기"}</button>}
            {!running && <button className={`btn sm${view === "history" ? " on" : ""}`} onClick={() => { setHistory(listHistory()); setView("history"); }}>기록{history.length ? ` ${history.length}` : ""}</button>}
            {!running && view !== "home" && <button className="btn sm primary" onClick={newAnalysis}>새 분석</button>}
            {status}
          </div>
        </div>
      </div>

      <main className="wrap">
        {view === "home" && !running && (
          <section className="hero">
            <h1>내 논문을 올려 주세요</h1>
            <p className="sub">인용마다 원문을 찾아 주장을 뒷받침하는지 판정하고, 근거가 약한 주장에는 논문을 추천합니다.</p>
            <DropZone file={file} onFile={setFile} />
            <div className="opts" style={{ justifyContent: "flex-end" }}>
              <label><input type="checkbox" checked={recommend} onChange={(e) => setRecommend(e.target.checked)} /> 보강할 논문 추천받기</label>
            </div>
            <div className="go">
              <button className="btn primary" disabled={!file || !api?.llm} onClick={run}>분석 시작</button>
            </div>
            {error && <div className="error">{error}</div>}
            {history.length > 0 && (
              <div className="recent">
                <div className="meta">최근 분석</div>
                {history.slice(0, 3).map((h) => (
                  <button key={h.id} className="recent-item" onClick={() => openHistory(h.id)}>
                    <span className="fname">{h.filename}</span><span className="meta">{fmtDate(h.at)}</span>
                  </button>
                ))}
              </div>
            )}
          </section>
        )}

        {running && (
          <section className={`progress-card${feed.length ? " wide" : ""}`}>
            <h2>분석하고 있어요</h2>
            <div className="meta">논문 길이와 인용 수에 따라 1분에서 5분 정도 걸립니다.</div>
            <ul className="steps">
              {steps.map((s, i) => {
                const cls = i < stepIndex ? "done" : i === stepIndex ? "now" : "";
                const count = stage?.text.match(/\d+\/\d+$/)?.[0];
                return (
                  <li key={s.key} className={cls}>
                    <span className="dot">{cls === "done" ? "✓" : ""}</span>
                    {s.label}
                    {cls === "now" && count && <span className="meta" style={{ marginLeft: "auto", marginTop: 0 }}>{count}</span>}
                  </li>
                );
              })}
            </ul>
            <div className="bar"><div style={{ width: `${Math.round(((Math.max(stepIndex, 0) + (stage?.frac ?? 0)) / steps.length) * 100)}%` }} /></div>
            {feed.length > 0 && <LiveFeed items={feed} />}
          </section>
        )}

        {view === "history" && !running && (
          <section>
            <h2 className="pagetitle">분석 기록</h2>
            <p className="sectionnote">이 브라우저에 저장된 분석 결과입니다. 다른 컴퓨터나 브라우저에서는 보이지 않고, 최근 20개까지 남습니다.</p>
            {history.length === 0 && <div className="card empty">아직 분석 기록이 없습니다.</div>}
            <div className="hist">
              {history.map((h) => (
                <div className="hist-item" key={h.id}>
                  <button className="hist-main" onClick={() => openHistory(h.id)}>
                    <div className="fname">{h.filename}</div>
                    <div className="meta">{fmtDate(h.at)} · {h.model}</div>
                    <div className="hist-stats">
                      <span><b>{h.supported}</b>/{h.judged} 주장 지지</span>
                      <span>인용 {h.pairs}쌍</span>
                    </div>
                  </button>
                  <button className="btn ghost sm" onClick={() => { deleteHistory(h.id); setHistory(listHistory()); if (h.id === historyId) newAnalysis(); }}>삭제</button>
                </div>
              ))}
            </div>
          </section>
        )}

        {view === "result" && result && !running && <Dashboard result={result} onChange={setResult} />}
      </main>
    </>
  );
}

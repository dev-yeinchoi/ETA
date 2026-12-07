"use client";

import { useEffect, useState } from "react";
import Dashboard from "./Dashboard";
import { analyze, health, type Health } from "@/lib/run";
import type { Result } from "@/lib/types";

type Saved = { file: string; label: string };

export default function Home() {
  const [file, setFile] = useState<File | null>(null);
  const [prevFile, setPrevFile] = useState<File | null>(null);
  const [recommend, setRecommend] = useState(true);
  const [busy, setBusy] = useState(false);
  const [step, setStep] = useState<{ text: string; frac: number } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<Result | null>(null);
  const [api, setApi] = useState<Health | null | undefined>(undefined);
  const [saved, setSaved] = useState<Saved[]>([]);

  useEffect(() => {
    health().then(setApi);
    fetch("/results/index.json").then((r) => (r.ok ? r.json() : [])).then(setSaved).catch(() => setSaved([]));
  }, []);

  async function run() {
    if (!file) return;
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      let previous: Result | null = null;
      if (prevFile) {
        previous = await analyze(prevFile, { recommend: false }, (t, d, n) => setStep({ text: `[이전 버전] ${t}`, frac: n ? d / n : 0 }));
      }
      const res = await analyze(file, { recommend, previous }, (t, d, n) => setStep({ text: t, frac: n ? d / n : 0 }));
      setResult(res);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
      setStep(null);
    }
  }

  async function loadSaved(f: string) {
    setError(null);
    const r = await fetch(`/results/${f}`);
    if (r.ok) setResult(await r.json());
    else setError("저장된 결과를 불러오지 못했습니다.");
  }

  async function loadJson(f: File) {
    try {
      setResult(JSON.parse(await f.text()));
      setError(null);
    } catch {
      setError("결과 JSON 파일을 읽지 못했습니다.");
    }
  }

  return (
    <main className="wrap">
      <header className="top">
        <div>
          <h1>ETA — Evidence Trace Assistant</h1>
          <p>내 논문 파일 하나로, 인용이 지금의 주장을 원문으로 뒷받침하는지 확인합니다.</p>
        </div>
        <div className="status">
          {api === undefined ? "서버 확인 중…" : api === null ? "⚠️ 분석 서버에 연결하지 못했습니다" :
            api.llm ? <>✅ 판정 모델 <code>{api.model}</code></> : `⚠️ ${api.provider} API 키 없음 — 저장된 결과만 볼 수 있습니다`}
        </div>
      </header>

      <section className="card">
        <div className="grid2">
          <label className="drop">
            <div className="t">내 논문 파일</div>
            <div className="s">{file ? file.name : "PDF 또는 Word(.docx)를 고르세요"}</div>
            <input type="file" accept=".pdf,.docx" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          </label>
          <label className="drop">
            <div className="t">이전 버전과 비교 (선택)</div>
            <div className="s">{prevFile ? prevFile.name : "수정 전 파일을 올리면 판정이 바뀐 인용을 보여줍니다"}</div>
            <input type="file" accept=".pdf,.docx" onChange={(e) => setPrevFile(e.target.files?.[0] ?? null)} />
          </label>
        </div>
        <div className="row" style={{ marginTop: 14 }}>
          <button className="primary" disabled={!file || busy || !api?.llm} onClick={run}>{busy ? "분석 중…" : "분석 시작"}</button>
          <label className="small"><input type="checkbox" checked={recommend} onChange={(e) => setRecommend(e.target.checked)} /> 추천 논문 찾기</label>
          {(file || prevFile) && !busy && <button onClick={() => { setFile(null); setPrevFile(null); }}>파일 지우기</button>}
        </div>
        {step && (
          <div style={{ marginTop: 12 }}>
            <div className="small">{step.text}</div>
            <div className="progress"><div style={{ width: `${Math.round(step.frac * 100)}%` }} /></div>
          </div>
        )}
        {error && <div className="error">{error}</div>}
        <p className="muted small" style={{ marginBottom: 0 }}>
          데모 원고:{" "}
          <a href="/samples/draft_v1.docx">수정 전</a> · <a href="/samples/draft_v2.docx">수정 후</a> ·{" "}
          <a href="/samples/draft_nocite.docx">인용 없는 판본</a>
        </p>
      </section>

      <section className="card">
        <div className="row">
          <b>저장된 결과</b>
          {saved.length === 0 && <span className="muted small">아직 없음</span>}
          {saved.map((s) => <button key={s.file} onClick={() => loadSaved(s.file)}>{s.label}</button>)}
          <label className="small" style={{ marginLeft: "auto" }}>
            결과 JSON 열기 <input type="file" accept=".json" onChange={(e) => e.target.files?.[0] && loadJson(e.target.files[0])} />
          </label>
        </div>
      </section>

      {result && <Dashboard result={result} onChange={setResult} />}
    </main>
  );
}

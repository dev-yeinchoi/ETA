"use client";

import { useEffect, useRef, useState, type DragEvent } from "react";
import Dashboard from "./Dashboard";
import { analyze, health, type Health, type Step } from "@/lib/run";
import { STRICTNESS_HELP, STRICTNESS_KO, type Result, type Strictness } from "@/lib/types";

const STEPS: { key: Step; label: string }[] = [
  { key: "extract", label: "원고 읽기" },
  { key: "fetch", label: "인용 논문 원문 찾기" },
  { key: "judge", label: "주장과 근거 대조" },
  { key: "recommend", label: "보강할 논문 찾기" },
];
const ACCEPT = ".pdf,.docx";

function okFile(f: File | undefined | null): f is File {
  return !!f && /\.(pdf|docx)$/i.test(f.name);
}

function DropZone({ file, onFile, small, title, hint }: {
  file: File | null; onFile: (f: File) => void; small?: boolean; title: string; hint: string;
}) {
  const [over, setOver] = useState(false);
  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    const f = e.dataTransfer.files?.[0];
    if (okFile(f)) onFile(f);
  };
  return (
    <label className={`drop${small ? " small" : ""}${over ? " over" : ""}${file ? " has" : ""}`}
      onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={onDrop}>
      {!small && <div className="ic">{file ? "📄" : "⬆"}</div>}
      <div className="t">{file ? file.name : title}</div>
      <div className="s">{file ? "다른 파일로 바꾸려면 클릭하세요" : hint}</div>
      <input type="file" accept={ACCEPT} onChange={(e) => { const f = e.target.files?.[0]; if (okFile(f)) onFile(f); }} />
    </label>
  );
}

export default function Home() {
  const [file, setFile] = useState<File | null>(null);
  const [prevFile, setPrevFile] = useState<File | null>(null);
  const [showPrev, setShowPrev] = useState(false);
  const [recommend, setRecommend] = useState(true);
  const [strictness, setStrictness] = useState<Strictness>("lenient");
  const [running, setRunning] = useState(false);
  const [stage, setStage] = useState<{ step: Step; text: string; frac: number; prev: boolean } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<Result | null>(null);
  const [api, setApi] = useState<Health | null | undefined>(undefined);
  const started = useRef(0);

  useEffect(() => { health().then(setApi); }, []);
  useEffect(() => {
    // 개발 중 화면 확인용: 저장한 결과를 바로 띄운다 (배포 빌드에는 들어가지 않음)
    if (process.env.NODE_ENV === "development") (window as unknown as { __etaLoad: (r: Result) => void }).__etaLoad = setResult;
  }, []);

  async function run() {
    if (!file) return;
    setRunning(true);
    setError(null);
    started.current = Date.now();
    try {
      let previous: Result | null = null;
      if (prevFile) {
        previous = await analyze(prevFile, { recommend: false, strictness },
          (t, d, n, s) => setStage({ step: s ?? "extract", text: t, frac: n ? d / n : 0, prev: true }));
      }
      const res = await analyze(file, { recommend, previous, strictness },
        (t, d, n, s) => setStage({ step: s ?? "extract", text: t, frac: n ? d / n : 0, prev: false }));
      setResult(res);
      window.scrollTo({ top: 0 });
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setRunning(false);
      setStage(null);
    }
  }

  function reset() {
    setResult(null);
    setFile(null);
    setPrevFile(null);
    setShowPrev(false);
    setError(null);
  }

  function download() {
    if (!result) return;
    const blob = new Blob([JSON.stringify(result, null, 1)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = result.filename.replace(/\.[^.]+$/, "") + ".eta.json";
    a.click();
  }

  const status = api === undefined ? null : api === null
    ? <span className="chip-status bad">분석 서버 연결 안 됨</span>
    : api.llm ? <span className="chip-status">판정 모델 {api.model}</span>
      : <span className="chip-status bad">{api.provider} API 키 없음</span>;

  const stepIndex = stage ? STEPS.findIndex((s) => s.key === stage.step) : -1;

  return (
    <>
      <div className="topbar">
        <div className="in">
          <div className="brand">ETA<small>내 논문의 인용이 주장을 뒷받침하는지 확인합니다</small></div>
          <div className="file">
            {result && <span className="fname" title={result.filename}>{result.filename}</span>}
            {result && <span className="chip-status" title={STRICTNESS_HELP[result.strictness ?? "standard"]}>판정 기준 {STRICTNESS_KO[result.strictness ?? "standard"]}</span>}
            {result && <button className="btn sm" onClick={download}>결과 내려받기</button>}
            {result && <button className="btn sm primary" onClick={reset}>다른 논문 분석</button>}
            {status}
          </div>
        </div>
      </div>

      <main className="wrap">
        {!result && !running && (
          <section className="hero">
            <h1>내 논문을 올려 주세요</h1>
            <p className="sub">인용마다 원문을 찾아 주장을 뒷받침하는지 판정하고, 근거가 약한 주장에는 논문을 추천합니다.</p>
            <DropZone file={file} onFile={setFile} title="논문 파일을 끌어다 놓거나 클릭해서 고르세요" hint="PDF 또는 Word(.docx)" />
            {showPrev && (
              <DropZone small file={prevFile} onFile={setPrevFile} title="이전 버전 파일" hint="고친 문장에서 판정이 어떻게 바뀌었는지 보여줍니다" />
            )}
            <div className="opts">
              {!showPrev
                ? <button className="linkbtn" onClick={() => setShowPrev(true)}>+ 이전 버전과 비교하기</button>
                : <button className="linkbtn" onClick={() => { setShowPrev(false); setPrevFile(null); }}>이전 버전 비교 빼기</button>}
              <span style={{ display: "flex", gap: 14, alignItems: "center" }}>
                <span className="seg" title={STRICTNESS_HELP[strictness]}>
                  판정 기준
                  {(["lenient", "standard"] as Strictness[]).map((k) => (
                    <button key={k} className={strictness === k ? "on" : ""} onClick={() => setStrictness(k)}>{STRICTNESS_KO[k]}</button>
                  ))}
                </span>
                <label><input type="checkbox" checked={recommend} onChange={(e) => setRecommend(e.target.checked)} /> 보강할 논문 추천받기</label>
              </span>
            </div>
            <div className="go">
              <button className="btn primary" disabled={!file || !api?.llm} onClick={run}>분석 시작</button>
            </div>
            {error && <div className="error">{error}</div>}
          </section>
        )}

        {running && (
          <section className="progress-card">
            <h2>{stage?.prev ? "이전 버전을 먼저 읽고 있어요" : "분석하고 있어요"}</h2>
            <div className="meta">논문 길이와 인용 수에 따라 1분에서 5분 정도 걸립니다.</div>
            <ul className="steps">
              {STEPS.filter((s) => recommend || s.key !== "recommend").map((s, i) => {
                const cls = stage?.prev ? "" : i < stepIndex ? "done" : i === stepIndex ? "now" : "";
                return (
                  <li key={s.key} className={cls}>
                    <span className="dot">{cls === "done" ? "✓" : ""}</span>
                    {s.label}
                    {cls === "now" && stage && <span className="meta" style={{ marginLeft: "auto", marginTop: 0 }}>{stage.text.replace(/^.*?(\d+\/\d+)$/, "$1")}</span>}
                  </li>
                );
              })}
            </ul>
            <div className="bar"><div style={{ width: `${Math.round(((stage?.prev ? 0 : Math.max(stepIndex, 0)) + (stage?.frac ?? 0)) / (recommend ? 4 : 3) * 100)}%` }} /></div>
          </section>
        )}

        {result && <Dashboard result={result} onChange={setResult} />}
      </main>
    </>
  );
}

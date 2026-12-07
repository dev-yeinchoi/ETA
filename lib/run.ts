// 분석 흐름: 추출 → 원문 확보 → 판정 → 추천 → 버전 비교. 단계마다 Python API(/api/py/*)를 부른다.
import type { ClaimRecommendations, Extracted, Judgment, Metrics, Result, Strictness, VerdictChange, Work } from "./types";

const MAX_RECOMMEND_CLAIMS = 12;

export type Step = "extract" | "fetch" | "judge" | "recommend" | "compare";
export type Progress = (step: string, done: number, total: number, stage?: Step) => void;

async function post<T>(path: string, body: unknown): Promise<T> {
  const r = await fetch(`/api/py/${path}`, {
    method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body),
  });
  if (!r.ok) throw new Error(await errorText(r));
  return r.json();
}

async function errorText(r: Response): Promise<string> {
  try {
    const j = await r.json();
    return typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail ?? j);
  } catch {
    return `${r.status} ${r.statusText}`;
  }
}

async function pool<T, R>(items: T[], n: number, fn: (t: T, i: number) => Promise<R>, tick?: () => void): Promise<R[]> {
  const out: R[] = new Array(items.length);
  let next = 0;
  async function worker() {
    while (next < items.length) {
      const i = next++;
      out[i] = await fn(items[i], i);
      tick?.();
    }
  }
  await Promise.all(Array.from({ length: Math.min(n, items.length) }, worker));
  return out;
}

/** eta.extract.ref_key 와 같은 규칙 */
export function refKey(author: string, year: string): string {
  if (author.startsWith("#")) return `num|${author.slice(1)}`;
  const name = author.normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/[^a-z]/g, "");
  return `${name}|${year}`;
}

export type Health = { llm: boolean; provider: string; model: string; available: string[] };

export async function health(): Promise<Health | null> {
  try {
    const r = await fetch("/api/py/health");
    return r.ok ? r.json() : null;
  } catch {
    return null;
  }
}

export async function metrics(result: Result): Promise<Metrics> {
  return post<Metrics>("metrics", { result });
}

async function extractFile(file: File): Promise<Extracted> {
  const fd = new FormData();
  fd.append("file", file);
  const r = await fetch("/api/py/extract", { method: "POST", body: fd });
  if (!r.ok) throw new Error(await errorText(r));
  return r.json();
}

export async function analyze(file: File, opts: { recommend: boolean; previous?: Result | null; strictness?: Strictness }, progress: Progress): Promise<Result> {
  const strictness: Strictness = opts.strictness ?? "standard";
  progress("원고에서 문장, 인용, 참고문헌을 읽는 중", 0, 1, "extract");
  const ex = await extractFile(file);
  const result: Result = { filename: ex.filename, model: "", extracted: ex, works: [], judgments: [], recommendations: [], changes: [], strictness };
  const h = await health();
  result.model = h?.model ?? "";

  const hasCitations = ex.sentences.some((s) => s.citations.length > 0);
  if (hasCitations) {
    const keys: string[] = [];
    for (const s of ex.sentences) for (const c of s.citations) {
      const k = refKey(c.author, c.year);
      if (!keys.includes(k)) keys.push(k);
    }
    const refs = new Map(ex.references.map((r) => [r.key, r]));
    let done = 0;
    progress(`인용 논문 ${keys.length}편의 원문을 찾는 중`, 0, keys.length, "fetch");
    result.works = await pool(keys, 4, async (k): Promise<Work> => {
      const ref = refs.get(k);
      if (!ref) return { ref_key: k, status: "not_found", title: "", authors: [], is_retracted: false, abstract: "" };
      try {
        return await post<Work>("fetch", { reference: ref });
      } catch {
        return { ref_key: k, status: "not_found", title: ref.title, authors: [], is_retracted: false, abstract: "" };
      }
    }, () => progress(`인용 논문 원문 찾기 ${++done}/${keys.length}`, done, keys.length, "fetch"));

    const byKey = new Map(result.works.map((w) => [w.ref_key, w]));
    const prevSame = (opts.previous?.strictness ?? "standard") === strictness;
    const prevByText = new Map((prevSame ? opts.previous?.judgments ?? [] : []).map((j) => [`${j.claim_text}||${j.ref_key}`, j]));
    const tasks = ex.sentences.flatMap((s) => s.citations.map((c) => ({ s, c })));
    done = 0;
    progress(`주장-인용 쌍 ${tasks.length}개를 판정하는 중`, 0, tasks.length, "judge");
    result.judgments = await pool(tasks, 4, async ({ s, c }): Promise<Judgment> => {
      const key = refKey(c.author, c.year);
      const reuse = prevByText.get(`${s.text}||${key}`);
      if (reuse) return { ...reuse, claim_id: s.id, section: s.section, user_confirmed: false };
      try {
        return await post<Judgment>("judge", { sentence: s, citation: c, work: byKey.get(key) ?? null, strictness });
      } catch (e) {
        return {
          claim_id: s.id, section: s.section, claim_text: s.text, citation: c, ref_key: key, work_title: byKey.get(key)?.title ?? "",
          retracted: false, verdict: "unverifiable", evidence_quote: "", secondary_citation: false, quote_verified: false,
          overclaim_flags: [], reason: `판정 요청이 실패했습니다: ${(e as Error).message}`, limitation: "", suggested_sentence: "",
          abstract: "", user_confirmed: false,
        };
      }
    }, () => progress(`주장-인용 쌍 판정 ${++done}/${tasks.length}`, done, tasks.length, "judge"));
  }

  if (opts.recommend) {
    const targets = (await post<{ claim_id: string; claim_text: string; reason_needed: string }[]>("targets", { result }))
      .slice(0, MAX_RECOMMEND_CLAIMS);
    const exclude = result.works.map((w) => w.doi).filter((d): d is string => !!d);
    let done = 0;
    progress(`추천 논문을 찾는 중 (주장 ${targets.length}개)`, 0, targets.length, "recommend");
    result.recommendations = await pool(targets, 4, async (t): Promise<ClaimRecommendations> => {
      try {
        return await post<ClaimRecommendations>("recommend", { ...t, exclude_dois: exclude });
      } catch {
        return { ...t, reason_needed: t.reason_needed as ClaimRecommendations["reason_needed"], recommendations: [] };
      }
    }, () => progress(`추천 논문 찾기 ${++done}/${targets.length}`, done, targets.length, "recommend"));
  }

  if (opts.previous) {
    progress("이전 버전과 비교하는 중", 0, 1, "compare");
    result.changes = await post<VerdictChange[]>("compare", { old: opts.previous, new: result });
    result.compared_with = opts.previous.filename;
  }
  return result;
}

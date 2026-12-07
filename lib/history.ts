// 분석 기록: 이 브라우저(localStorage)에 저장한다. 서버에는 남지 않는다.
import type { Result } from "./types";

export interface HistoryItem {
  id: string; filename: string; at: string; model: string;
  pairs: number; supported: number; judged: number; claims: number;
}

const INDEX = "eta:history";
const KEY = (id: string) => `eta:result:${id}`;
const MAX = 20;

function readIndex(): HistoryItem[] {
  try { return JSON.parse(localStorage.getItem(INDEX) || "[]"); } catch { return []; }
}
function writeIndex(items: HistoryItem[]) {
  try { localStorage.setItem(INDEX, JSON.stringify(items)); } catch { /* 저장 공간이 없으면 기록만 못 남긴다 */ }
}

export function listHistory(): HistoryItem[] { return readIndex(); }

function summary(r: Result) {
  const byClaim = new Map<string, string[]>();
  r.judgments.forEach((j) => byClaim.set(j.claim_id, [...(byClaim.get(j.claim_id) ?? []), j.verdict]));
  const vs = [...byClaim.values()];
  return {
    pairs: r.judgments.length, claims: vs.length,
    judged: vs.filter((v) => v.some((x) => x !== "unverifiable")).length,
    supported: vs.filter((v) => v.includes("support")).length,
  };
}

/** 결과를 저장하고 id를 돌려준다. 같은 id면 덮어쓴다. 공간이 모자라면 오래된 기록부터 지운다. */
export function saveHistory(r: Result, id?: string): string {
  const key = id ?? `${Date.now()}`;
  const items = readIndex().filter((x) => x.id !== key);
  const item: HistoryItem = { id: key, filename: r.filename, at: new Date().toISOString(), model: r.model, ...summary(r) };
  if (id) item.at = readIndex().find((x) => x.id === id)?.at ?? item.at;
  items.unshift(item);
  while (items.length > MAX) { const old = items.pop()!; try { localStorage.removeItem(KEY(old.id)); } catch { /* */ } }
  for (;;) {
    try { localStorage.setItem(KEY(key), JSON.stringify(r)); break; } catch {
      const old = items.length > 1 ? items.pop()! : null;
      if (!old || old.id === key) return key;
      try { localStorage.removeItem(KEY(old.id)); } catch { /* */ }
    }
  }
  writeIndex(items);
  return key;
}

export function loadHistory(id: string): Result | null {
  try { const s = localStorage.getItem(KEY(id)); return s ? JSON.parse(s) : null; } catch { return null; }
}

export function deleteHistory(id: string) {
  writeIndex(readIndex().filter((x) => x.id !== id));
  try { localStorage.removeItem(KEY(id)); } catch { /* */ }
}

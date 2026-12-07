"""평가셋 채점 (PRD '성공 기준과 평가셋').

사용:
  python scripts/evaluate.py                    # data/samples의 v1·v2를 분석하고 data/gold.csv로 채점
  python scripts/evaluate.py --rerun            # 캐시 없이 한 번 더 돌려 재실행 일치도 확인
  python scripts/evaluate.py --save             # 결과를 data/results/와 public/results/에 저장 (데모 대비책용)

GEMINI_API_KEY가 필요하다.
"""
from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

from eta.extract import norm_name  # noqa: E402
from eta.llm import get_llm  # noqa: E402
from eta.pipeline import analyze, save_result  # noqa: E402
from eta.rules import VERDICTS  # noqa: E402

RISKY = {("not_support", "support"), ("partial", "support")}   # (정답, 도구): 잘못 안심시키는 오류


def load_gold() -> list[dict]:
    with open(ROOT / "data" / "gold.csv", newline="") as f:
        return list(csv.DictReader(f))


def find(js, row):
    for j in js:
        if j.claim_text.strip() == row["claim_text"].strip() and norm_name(j.citation.author) == norm_name(row["cited_author"]):
            return j
    return None


def score(results: dict, gold: list[dict]) -> dict:
    confusion: Counter = Counter()
    rows_out = []
    risky = page_ok = page_total = flag_hit = flag_total = 0
    for row in gold:
        j = find(results[row["version"]].judgments, row)
        got = j.verdict if j else "(없음)"
        exp = row["expected_verdict"]
        confusion[(exp, got)] += 1
        if (exp, got) in RISKY:
            risky += 1
        if j and j.page and row["expected_pages"]:
            page_total += 1
            page_ok += str(j.page) in row["expected_pages"].split(";")
        if row["expected_flags"]:
            flag_total += 1
            flag_hit += bool(j and set(row["expected_flags"].split(";")) <= set(j.overclaim_flags))
        rows_out.append((row["pair_id"], exp, got, j.page if j else None, ",".join(j.overclaim_flags) if j else ""))
    agree = sum(n for (e, g), n in confusion.items() if e == g)
    tried = [j for r in results.values() for j in r.judgments if j.first_try_verified is not None and j.evidence_quote]
    return dict(rows=rows_out, agree=agree, total=len(gold), confusion=confusion, risky=risky,
                page=(page_ok, page_total), flags=(flag_hit, flag_total),
                first_try=(sum(1 for j in tried if j.first_try_verified), len(tried)))


def main() -> None:
    load_dotenv(ROOT / ".env")
    ap = argparse.ArgumentParser()
    ap.add_argument("--rerun", action="store_true")
    ap.add_argument("--save", action="store_true")
    args = ap.parse_args()
    llm = get_llm()
    if llm is None:
        sys.exit("GEMINI_API_KEY가 없습니다. .env에 넣어 주세요.")

    s = ROOT / "data" / "samples"
    say = lambda m, f: print(f"  [{f:4.0%}] {m}", flush=True)  # noqa: E731
    print("v1 분석"); v1 = analyze(s / "draft_v1.docx", llm, progress=say, recommend=args.save)
    print("v2 분석"); v2 = analyze(s / "draft_v2.docx", llm, progress=say, previous=v1, recommend=args.save)
    results = {"v1": v1, "v2": v2}
    sc = score(results, load_gold())

    print("\n쌍별 결과 (pair, 정답, 도구, 페이지, 경고)")
    for r in sc["rows"]:
        mark = "OK " if r[1] == r[2] else "XX "
        print(" ", mark, *r)
    print(f"\n판정 일치: {sc['agree']}/{sc['total']}")
    print(f"위험 오류(정답은 지지 아님, 도구는 지지): {sc['risky']}건  ← 목표 0건")
    print(f"페이지 정확도: {sc['page'][0]}/{sc['page'][1]}")
    print(f"과장 탐지: {sc['flags'][0]}/{sc['flags'][1]}")
    print(f"구절 검증 첫 시도 통과: {sc['first_try'][0]}/{sc['first_try'][1]}")
    print(f"버전 비교에서 판정이 바뀐 쌍: {[(c.old_verdict, c.new_verdict) for c in v2.changes]}")
    print("\n혼동표 (행=정답, 열=도구)")
    cols = VERDICTS + ["(없음)"]
    print("            " + " ".join(f"{c[:8]:>9}" for c in cols))
    for e in VERDICTS:
        print(f"{e[:11]:>11} " + " ".join(f"{sc['confusion'][(e, g)]:>9}" for g in cols))

    if args.rerun:
        print("\n캐시 없이 다시 실행해 재현성 확인")
        v2b = analyze(s / "draft_v2.docx", llm, recommend=False, use_cache=False)
        a = {(j.claim_id, j.ref_key): j.verdict for j in v2.judgments}
        b = {(j.claim_id, j.ref_key): j.verdict for j in v2b.judgments}
        same = sum(1 for k in a if a[k] == b.get(k))
        print(f"재실행 일치: {same}/{len(a)}")

    if args.save:
        nocite = analyze(s / "draft_nocite.docx", llm, progress=say)
        import json
        public = ROOT / "public" / "results"
        public.mkdir(parents=True, exist_ok=True)
        index = []
        for name, label, r in [("demo_v2_vs_v1", "수정 후 원고 (이전 버전과 비교)", v2),
                               ("demo_v1", "수정 전 원고", v1), ("demo_nocite", "인용 없는 원고", nocite)]:
            print("저장:", save_result(r, name))
            (public / f"{name}.json").write_text(r.model_dump_json())
            index.append({"file": f"{name}.json", "label": label})
        (public / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1))
        print("화면용 저장:", public)


if __name__ == "__main__":
    main()

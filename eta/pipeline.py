"""전체 흐름: 추출 → 원문 확보 → 판정 → (추천, 버전 비교)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, Optional

from .extract import cited_reference_keys, extract
from .fetch import fetch_all
from .judge import judge_all, make_role_classifier
from .llm import JSONModel
from .schema import Result

Progress = Callable[[str, float], None]

RESULTS_DIR = Path(__file__).resolve().parent.parent / "data" / "results"


def analyze(path: str | Path, llm: JSONModel, progress: Optional[Progress] = None,
            previous: Optional[Result] = None, recommend: bool = True, use_cache: bool = True,
            strictness: str = "standard") -> Result:
    say = progress or (lambda msg, frac: None)

    say("1/4 원고에서 문장, 인용, 참고문헌을 뽑는 중", 0.05)
    ex = extract(path, role_classifier=make_role_classifier(llm))
    res = Result(filename=ex.filename, model=llm.model, extracted=ex, strictness=strictness)

    if ex.has_citations:
        keys = cited_reference_keys(ex)
        say(f"2/4 인용 논문 {len(keys)}편의 원문을 찾는 중", 0.15)
        res.works = fetch_all(ex.references, keys)
        say("3/4 주장-인용 쌍을 판정하는 중", 0.3)
        res.judgments = judge_all(
            ex, res.works, llm, use_cache=use_cache, strictness=strictness,
            progress=lambda d, n: say(f"3/4 주장-인용 쌍 판정 {d}/{n}", 0.3 + 0.45 * d / max(n, 1)),
        )
    if recommend:
        from .recommend import recommend_all

        say("4/4 추천 논문을 찾는 중", 0.8)
        res.recommendations = recommend_all(res, llm)
    if previous is not None:
        from .compare import compare_results

        res.changes = compare_results(previous, res)
        res.compared_with = previous.filename
    say("완료", 1.0)
    return res


def save_result(res: Result, name: Optional[str] = None) -> Path:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    f = RESULTS_DIR / f"{name or Path(res.filename).stem}.json"
    f.write_text(res.model_dump_json(indent=1))
    return f


def load_result(path_or_text: str | Path) -> Result:
    p = Path(str(path_or_text))
    text = p.read_text() if len(str(path_or_text)) < 500 and p.exists() else str(path_or_text)
    return Result.model_validate(json.loads(text))


def list_saved_results() -> list[Path]:
    if not RESULTS_DIR.exists():
        return []
    return sorted(RESULTS_DIR.glob("*.json"))

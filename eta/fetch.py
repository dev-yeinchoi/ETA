"""2단계: 참고문헌 항목을 OpenAlex로 찾고, 오픈 액세스 PDF를 내려받는다.

모든 외부 요청은 data/cache/를 먼저 본다.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Optional

import requests
from rapidfuzz import fuzz

from .extract import norm_name
from .schema import Reference, Work

OPENALEX = "https://api.openalex.org"
TITLE_MATCH_MIN = 85


def cache_dir() -> Path:
    default = Path("/tmp/eta-cache") if os.environ.get("VERCEL") else Path(__file__).resolve().parent.parent / "data" / "cache"
    d = Path(os.environ.get("ETA_CACHE_DIR", default))
    d.mkdir(parents=True, exist_ok=True)
    return d


def _mailto() -> dict:
    email = os.environ.get("OPENALEX_EMAIL", "").strip()
    return {"mailto": email} if email else {}


def _session() -> requests.Session:
    s = requests.Session()
    s.headers["User-Agent"] = "ETA-Evidence-Trace-Assistant/0.1 (research demo)"
    return s


def get_json(path: str, params: Optional[dict] = None, use_cache: bool = True) -> Optional[dict]:
    params = {**(params or {}), **_mailto()}
    key = hashlib.sha256((path + json.dumps(params, sort_keys=True)).encode()).hexdigest()[:24]
    f = cache_dir() / "openalex" / f"{key}.json"
    if use_cache and f.exists():
        return json.loads(f.read_text())
    try:
        r = _session().get(OPENALEX + path, params=params, timeout=30)
    except requests.RequestException:
        return None
    if r.status_code != 200:
        return None
    try:
        data = r.json()
    except ValueError:
        return None
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data))
    return data


def norm_title(t: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", (t or "").lower()).strip()


def title_matches(a: str, b: str) -> bool:
    if not a or not b:
        return False
    return fuzz.token_sort_ratio(norm_title(a), norm_title(b)) >= TITLE_MATCH_MIN


def abstract_from_index(inv: Optional[dict]) -> str:
    if not inv:
        return ""
    pos: dict[int, str] = {}
    for word, idxs in inv.items():
        for i in idxs:
            pos[i] = word
    return " ".join(pos[i] for i in sorted(pos))


def _author_matches(w: dict, ref: Reference) -> bool:
    authors = [a.get("author", {}).get("display_name", "") for a in w.get("authorships", [])]
    if not authors:
        return False
    last = norm_name(authors[0].split()[-1])
    target = norm_name(ref.first_author)
    return last == target or target in norm_name(authors[0])


def find_openalex(ref: Reference) -> tuple[Optional[dict], str]:
    """(work, status). status: ok | not_found | title_mismatch"""
    candidates: list[dict] = []
    if ref.doi:
        w = get_json(f"/works/https://doi.org/{ref.doi}")
        if w:
            candidates.append(w)
    if ref.title:
        res = get_json("/works", {"search": ref.title, "per-page": 5})
        candidates.extend((res or {}).get("results", []))
    if not candidates:
        return None, "not_found"
    for w in candidates:
        if ref.title:
            if title_matches(ref.title, w.get("title") or ""):
                return w, "ok"
        elif str(w.get("publication_year")) == ref.year and _author_matches(w, ref):
            return w, "ok"
    return None, "title_mismatch"


def _arxiv_pdf(url: str) -> Optional[str]:
    m = re.search(r"arxiv\.org/(?:abs|pdf)/([\w.\-/]+?)(?:v\d+)?(?:\.pdf)?$", url or "")
    return f"https://arxiv.org/pdf/{m.group(1)}" if m else None


def pdf_candidates(w: dict) -> list[tuple[str, str]]:
    """오픈 액세스 PDF 후보 (주소, 판본). arXiv → 기관 저장소 → 출판사 순서로 시도한다.
    출판사 사이트는 자동 다운로드를 막는 경우가 많아 뒤로 둔다."""
    out: list[tuple[str, str]] = []
    locs = [w.get("best_oa_location") or {}] + (w.get("locations") or [])
    for loc in locs:
        for url in (loc.get("pdf_url"), loc.get("landing_page_url")):
            a = _arxiv_pdf(url or "") if url and "arxiv.org" in url else None
            if a and (a, "arxiv") not in out:
                out.append((a, "arxiv"))
    for want in ("repository", "publisher"):
        for loc in locs:
            url = loc.get("pdf_url")
            if not url or not (loc.get("is_oa") or loc is locs[0]) or any(u == url for u, _ in out):
                continue
            src = ((loc.get("source") or {}).get("type") or "")
            kind = "repository" if src == "repository" else "publisher"
            if kind == want:
                out.append((url, kind))
    return out


def pick_pdf_url(w: dict) -> tuple[Optional[str], Optional[str]]:
    c = pdf_candidates(w)
    return c[0] if c else (None, None)


def download_pdf(url: str, name: str) -> Optional[Path]:
    f = cache_dir() / "pdfs" / f"{name}.pdf"
    if f.exists() and f.stat().st_size > 1000:
        return f
    try:
        r = _session().get(url, timeout=60, allow_redirects=True)
    except requests.RequestException:
        return None
    if r.status_code != 200 or not r.content.startswith(b"%PDF"):
        return None
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(r.content)
    return f


def load_pdf_pages(path: str | Path) -> list[str]:
    import pymupdf

    with pymupdf.open(str(path)) as doc:
        return [p.get_text() for p in doc]


def fetch_work(ref: Reference) -> Work:
    w, status = find_openalex(ref)
    if w is None:
        return Work(ref_key=ref.key, status=status, title=ref.title)  # type: ignore[arg-type]
    oid = (w.get("id") or "").rsplit("/", 1)[-1]
    work = Work(
        ref_key=ref.key,
        status="ok",
        openalex_id=oid,
        doi=(w.get("doi") or "").replace("https://doi.org/", "") or ref.doi,
        title=w.get("title") or ref.title,
        year=w.get("publication_year"),
        authors=[a.get("author", {}).get("display_name", "") for a in w.get("authorships", [])][:10],
        is_retracted=bool(w.get("is_retracted")),
        abstract=abstract_from_index(w.get("abstract_inverted_index")),
    )
    candidates = pdf_candidates(w)
    if not candidates:
        work.status = "no_oa"
        return work
    path = None
    for url, version in candidates[:4]:
        path = download_pdf(url, oid)
        if path is not None:
            work.pdf_url, work.version = url, version  # type: ignore[assignment]
            break
    if path is None:
        work.pdf_url, work.version = candidates[0]  # type: ignore[assignment]
        work.status = "download_failed"
        return work
    pages = load_pdf_pages(path)
    if sum(len(p) for p in pages) < 1000:
        work.status = "no_text"
        return work
    work.pdf_path = str(path)
    return work


def ensure_pdf(work: Work) -> Optional[str]:
    """서버리스에서는 요청마다 다른 인스턴스일 수 있어, PDF가 없으면 다시 내려받는다."""
    if work.pdf_path and Path(work.pdf_path).exists():
        return work.pdf_path
    if not work.pdf_url:
        return None
    path = download_pdf(work.pdf_url, work.openalex_id or norm_title(work.title)[:40] or "paper")
    work.pdf_path = str(path) if path else None
    return work.pdf_path


def fetch_all(refs: list[Reference], keys: list[str]) -> list[Work]:
    by_key = {r.key: r for r in refs}
    works = []
    for k in keys:
        r = by_key.get(k)
        if r is None:
            works.append(Work(ref_key=k, status="not_found"))
        else:
            works.append(fetch_work(r))
    return works

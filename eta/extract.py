"""1단계: 내 논문 파일을 읽어 섹션, 문장, 본문 인용, 참고문헌을 뽑는다."""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Callable, Optional

from .schema import Extracted, InTextCitation, Reference, Sentence

ALLOWED_SUFFIXES = {".pdf", ".docx"}

REF_HEADING = re.compile(r"^\s*(\d+[.)]?\s*)?(참\s*고\s*문\s*헌|references?|bibliography|works cited)\s*$", re.I)
KNOWN_HEADINGS = re.compile(
    r"^(초록|요약|사사|감사의글|서론|선행\s*연구|이론적\s*배경|배경|연구\s*가설|가설|연구\s*방법|방법|결과|논의|결론|"
    r"abstract|introduction|related work|background|hypothes[ie]s|methods?|results?|discussion|conclusions?)$",
    re.I,
)
NUMBERED_HEADING = re.compile(r"^(\d+(\.\d+)*\.?|[IVX]+\.)\s+\S.{0,40}$")

_SURNAME = r"[A-Z][\w'’\-]+(?:\s[A-Z][\w'’\-]+)?"
PAREN_GROUP = re.compile(r"\(([^()]*?\d{4}[a-z]?)\)")
PAREN_PART = re.compile(
    rf"({_SURNAME})(?:\s+(?:et\s+al\.?|(?:&|and)\s+{_SURNAME}))?,?\s+(\d{{4}})[a-z]?"
)
NARRATIVE = re.compile(
    rf"({_SURNAME})(?:\s+(?:et\s+al\.?|(?:&|and)\s+{_SURNAME}))?\s*\((\d{{4}})[a-z]?\)"
)
NUM_GROUP = re.compile(r"\[(\s*\d{1,3}(?:\s*[-\u2013,]\s*\d{1,3})*\s*)\]")
NUM_REF_START = re.compile(r"^\s*(?:\[(\d{1,3})\]|(\d{1,3})\.\s)")
ANY_YEAR = re.compile(r"\b(19[5-9]\d|20[0-4]\d)[a-z]?\b")
QUOTED_TITLE = re.compile(r"[“\"]([^”\"]{8,})[”\"]")
HANGUL = re.compile(r"[가-힣]")
REF_LIKE_START = re.compile(r"^(?:\[\d{1,3}\]\s*|\d{1,3}\.\s+)?[A-Z가-힣][\w'’\-]*(?:[ -][A-Z][\w'’\-]+)*,\s+(?:[A-Z가-힣][a-z]*|[A-Z]\.)")
YEAR_DOT = re.compile(r"(?:^|[\s(,])((?:19|20)\d{2})[a-z]?[.),]")
DOI_RE = re.compile(r"10\.\d{4,9}/[^\s]+")
YEAR_IN_REF = re.compile(r"\((\d{4})[a-z]?\)")

_PROTECT = [
    (re.compile(r"\bet al\."), "et al§"),
    (re.compile(r"\b(e\.g|i\.e|cf|vs|Fig|pp|Vol|No)\."), r"\1§"),
    (re.compile(r"\b(H\d+[a-z]?)\."), r"\1§"),
    (re.compile(r"\b([A-Z])\.(?=\s?[A-Z]\.|\s[A-Z][a-z])"), r"\1§"),
]
SENT_SPLIT = re.compile(r"(?<=[.!?。])\s+|(?<=[가-힣\])][.!?])(?=[가-힣])")

OWN_FRAMING = re.compile(r"^(본\s*연구|이\s*연구|본\s*논문|이\s*논문|우리는|우리\s|we\s|this (study|paper)|in this (study|paper))", re.I)


class UnsupportedFile(ValueError):
    pass


def norm_name(name: str) -> str:
    s = unicodedata.normalize("NFKD", name)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z]", "", s.lower())


def ref_key(author: str, year: str) -> str:
    """APA: 'zhang|2020'. 번호식 인용 [4]: author='#4' → 'num|4'."""
    if author.startswith("#"):
        return f"num|{author[1:]}"
    return f"{norm_name(author)}|{year}"


# ---------- 파일 읽기 ----------

def _is_heading_text(text: str) -> bool:
    t = text.strip()
    if not t or len(t) > 45:
        return False
    core = re.sub(r"^(\d+(\.\d+)*\.?|[IVX]+\.)\s*", "", t).replace(" ", "")
    if REF_HEADING.match(t) or KNOWN_HEADINGS.match(core):
        return True
    # 번호가 붙은 짧은 줄. 목록 항목(콜론, 쉼표, 문장 끝)은 제목이 아니다
    return bool(NUMBERED_HEADING.match(t)) and not re.search(r"[:：,]|[.다]$", t)


def read_blocks(path: str | Path) -> list[tuple[str, str]]:
    """파일을 (kind, text) 목록으로 읽는다. kind는 'title' | 'heading' | 'para'."""
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise UnsupportedFile(f"지원하지 않는 형식입니다: {suffix or '(확장자 없음)'}. PDF와 Word(.docx)만 올릴 수 있습니다.")
    if suffix == ".docx":
        return _read_docx(p)
    return _read_pdf(p)


def _read_docx(p: Path) -> list[tuple[str, str]]:
    from docx import Document

    out: list[tuple[str, str]] = []
    for para in Document(str(p)).paragraphs:
        text = para.text.strip()
        if not text:
            continue
        style = (para.style.name or "").lower() if para.style is not None else ""
        if style == "title":
            out.append(("title", text))
        elif style.startswith("heading") or _is_heading_text(text):
            out.append(("heading", text))
        else:
            out.append(("para", text))
    return out


def _join_lines(lines: list[str]) -> str:
    text = ""
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if text.endswith("-") and line[:1].islower():
            text = text[:-1] + line
        elif text and HANGUL.match(text[-1]) and HANGUL.match(line[0]):
            text += line          # 한글 줄바꿈은 단어 중간에서도 일어나므로 붙인다
        elif text:
            text += " " + line
        else:
            text = line
    return text


PAGE_NUMBER = re.compile(r"^[-\u2013\s]*\d{1,4}[-\u2013\s]*$")


def _pdf_page_blocks(page) -> list[dict]:
    """한 쪽의 텍스트 블록을 읽는 순서대로. 2단 편집이면 위쪽 전체 폭 → 왼쪽 단 → 오른쪽 단."""
    W, H = page.rect.width, page.rect.height
    blocks = []
    for b in page.get_text("blocks"):
        if b[6] != 0:
            continue
        lines = [ln for ln in b[4].split("\n") if ln.strip()]
        if not lines:
            continue
        x0, y0, x1, y1 = b[:4]
        blocks.append({"x0": x0, "y0": y0, "x1": x1, "y1": y1, "lines": lines,
                       "full": (x1 - x0) > 0.6 * W, "col": 0 if (x0 + x1) / 2 < W / 2 else 1,
                       "margin": y1 < 0.06 * H or y0 > 0.94 * H})
    cols = [b for b in blocks if not b["full"]]
    two_col = bool(cols) and {b["col"] for b in cols} == {0, 1}
    if not two_col:
        return sorted(blocks, key=lambda b: (b["y0"], b["x0"]))
    top = min(b["y0"] for b in cols)
    head = sorted([b for b in blocks if b["full"] and b["y0"] < top], key=lambda b: b["y0"])
    tail = sorted([b for b in blocks if b["full"] and b["y0"] >= top], key=lambda b: b["y0"])
    left = sorted([b for b in cols if b["col"] == 0], key=lambda b: b["y0"])
    right = sorted([b for b in cols if b["col"] == 1], key=lambda b: b["y0"])
    return head + left + right + tail


def _read_pdf(p: Path) -> list[tuple[str, str]]:
    import pymupdf

    doc = pymupdf.open(str(p))
    pages = [_pdf_page_blocks(page) for page in doc]

    # 머리말·꼬리말: 여러 쪽에 똑같이 나오는 줄, 쪽 번호, 쪽 위아래 여백의 짧은 줄
    from collections import Counter
    seen = Counter()
    for blocks in pages:
        for t in {" ".join(b["lines"]).strip() for b in blocks}:
            seen[t] += 1
    repeated = {t for t, n in seen.items() if n >= 2 and len(pages) >= 2}

    out: list[tuple[str, str]] = []
    total_chars = 0
    para: list[str] = []
    prev = None

    def flush():
        nonlocal para
        if para:
            out.append(("para", _join_lines(para)))
            para = []

    for blocks in pages:
        for b in blocks:
            text = _join_lines(b["lines"])
            if (not text or PAGE_NUMBER.match(text) or " ".join(b["lines"]).strip() in repeated
                    or (b["margin"] and len(text) < 80)):
                continue
            total_chars += len(text)
            # 블록 안에 제목 줄이 섞여 있으면(PDF가 제목과 본문을 한 블록으로 묶는 경우) 그 줄에서 나눈다
            lines = b["lines"]
            heads = [i for i, ln in enumerate(lines) if _is_heading_text(ln.strip())]
            if heads:
                chunk: list[str] = []
                for i, ln in enumerate(lines):
                    if i in heads:
                        if chunk:
                            para.extend(chunk)
                            chunk = []
                        flush()
                        out.append(("heading", ln.strip()))
                    else:
                        chunk.append(ln)
                para.extend(chunk)
                prev = b
                continue
            # 앞 문단이 문장 중간에서 끝났으면(단·쪽이 바뀌어도) 그대로 잇는다.
            # 문장이 끝났다면 같은 단에서 줄 간격만큼 붙어 있고 들여쓰기가 없을 때만 같은 문단이다.
            line_h = (b["y1"] - b["y0"]) / max(len(b["lines"]), 1)
            ended = bool(re.search(r"[.!?](\s*\[[\d,\s\-\u2013]+\])?\.?$", para[-1].strip())) if para else True
            close = (prev is not None and b["col"] == prev["col"] and 0 <= b["y0"] - prev["y1"] < 0.8 * line_h
                     and b["x0"] <= prev["x0"] + 3)
            same_para = bool(para) and prev is not None and (not ended or close)
            if not same_para:
                flush()
            para.extend(b["lines"])
            prev = b
    flush()
    if total_chars < 40:
        raise UnsupportedFile("PDF에서 텍스트를 뽑을 수 없습니다. 스캔한 PDF는 지원하지 않습니다(OCR은 다음 단계).")
    return out


# ---------- 문장, 인용, 참고문헌 ----------

def split_sentences(text: str) -> list[str]:
    protected = text
    for pat, rep in _PROTECT:
        protected = pat.sub(rep, protected)
    parts = SENT_SPLIT.split(protected)
    return [s.replace("§", ".").strip() for s in parts if s.strip()]


def find_citations(sentence: str) -> list[InTextCitation]:
    found: list[InTextCitation] = []
    seen: set[str] = set()

    def add(c: InTextCitation) -> None:
        k = ref_key(c.author, c.year)
        if k not in seen:
            seen.add(k)
            found.append(c)

    for group in PAREN_GROUP.finditer(sentence):
        for part in group.group(1).split(";"):
            m = PAREN_PART.search(part)
            if m:
                add(InTextCitation(author=m.group(1), year=m.group(2), raw=part.strip()))
                # 'Braun and Clarke 2006, 2019' → 같은 저자의 다른 연도도 따로 센다
                for y in re.findall(r",\s*(\d{4})[a-z]?\b", part[m.end():]):
                    add(InTextCitation(author=m.group(1), year=y, raw=f"{m.group(1)} {y}"))
    for m in NARRATIVE.finditer(sentence):
        add(InTextCitation(author=m.group(1), year=m.group(2), raw=m.group(0)))
    # 번호식 인용: [1], [4, 5], [6-8]
    for m in NUM_GROUP.finditer(sentence):
        for part in re.split(r"\s*,\s*", m.group(1).strip()):
            rng = re.match(r"(\d+)\s*[-\u2013]\s*(\d+)$", part)
            nums = range(int(rng.group(1)), int(rng.group(2)) + 1) if rng else [int(part)] if part.isdigit() else []
            for n in nums:
                if 0 < n < 500:
                    add(InTextCitation(author=f"#{n}", year="", raw=f"[{n}]"))
    return found


def _title_after_authors(text: str) -> str:
    """번호식·IEEE식 항목에서 제목 찾기: 따옴표 안 → 없으면 저자 목록 다음 조각."""
    q = QUOTED_TITLE.search(text)
    if q:
        return q.group(1).strip().rstrip(",.")
    parts = [x.strip() for x in re.split(r"(?<=[.])\s+", text) if x.strip()]
    for x in parts[1:]:
        if len(x) >= 15 and not re.match(r"^(In |Proc|vol|pp|https?://|doi)", x, re.I):
            return x.rstrip(".")
    return ""


PARTICLES = {"de", "van", "von", "der", "den", "le", "la", "di", "da", "del", "du", "mac", "st"}


def _first_surname(body: str) -> str:
    """첫 저자의 성.
    'Y. Zhang, …' → Zhang · 'Zhang, Y., …' → Zhang · 'Wang, Xuezhi, …' → Wang · 'De Paoli, Stefano' → De Paoli
    'Ross C. Anderson, …'(ACM: 이름이 앞) → Anderson · '홍길동, …' → 홍길동"""
    chunk = re.sub(r"\bet al\.?", "", re.split(r",|\band\b|&", body)[0]).strip().rstrip(".")
    m = re.match(r"^(?:[A-Z]\.\s?-?)+\s*([A-Z][\w'’\-]+(?:\s[A-Z][\w'’\-]+)?)", chunk)
    if m:
        return m.group(1)
    words = chunk.split()
    if len(words) <= 1 or words[0].lower() in PARTICLES:
        return chunk                      # 성이 먼저 오는 형식
    return words[-1]                      # 이름이 먼저 오는 형식


def match_references(citations: list[InTextCitation], refs: list[Reference]) -> list[Reference]:
    """본문 인용과 참고문헌 항목을 연도 + 성으로 짝짓고, 항목의 key를 본문 인용의 key로 맞춘다.
    성 표기가 조금 달라도(De Paoli/Paoli, 하이픈, 악센트) 짝지을 수 있게 느슨하게 비교한다."""
    out = list(refs)
    used: set[int] = set()
    for c in citations:
        if c.author.startswith("#"):
            continue
        k = ref_key(c.author, c.year)
        if any(r.key == k for r in out):
            continue
        n = norm_name(c.author)
        for i, r in enumerate(out):
            if i in used or r.key.startswith("num|") or r.year[:4] != c.year[:4]:
                continue
            fa = norm_name(r.first_author)
            words = [norm_name(w) for w in re.split(r"[\s\-]", r.first_author) if w]
            if n and (n == fa or fa.endswith(n) or n.endswith(fa) or n in words or (words and n.endswith(words[-1]))):
                out[i] = r.model_copy(update={"key": k})
                used.add(i)
                break
    return out


def parse_reference(raw: str) -> Optional[Reference]:
    raw = raw.strip()
    dm = DOI_RE.search(raw)
    doi = dm.group(0).rstrip(".,;") if dm else None
    nm = NUM_REF_START.match(raw)
    if nm:  # 번호식: [4] 저자, "제목," ..., 2021.
        num = nm.group(1) or nm.group(2)
        body = raw[nm.end():].strip()
        ym = YEAR_IN_REF.search(body) or ANY_YEAR.search(body)
        year = ym.group(1) if ym else ""
        first_author = _first_surname(body)
        if YEAR_IN_REF.search(body):
            apa = parse_reference(body)
            title = apa.title if apa else _title_after_authors(body)
        else:
            title = _title_after_authors(body)
        return Reference(key=f"num|{int(num)}", raw=raw, first_author=first_author, year=year, title=title, doi=doi)

    ym = YEAR_IN_REF.search(raw)
    if not ym:
        # Chicago·ACM 저자-연도식: 'Wang, Xuezhi, Jason Wei. 2023. Title. …' / 'Xuezhi Wang. 2023. Title.'
        yd = YEAR_DOT.search(raw[:400])
        if not yd:
            return None
        year = yd.group(1)
        after = raw[yd.end():].strip()
        q = QUOTED_TITLE.search(after[:400])
        if q:
            title = q.group(1).strip().rstrip(",.")
        else:
            tm = re.match(r"(.+?[^A-Z])\.(?:\s|$)", after)
            title = tm.group(1).strip() if tm else after[:200]
        first_author = _first_surname(raw[: yd.start() + 1])
        return Reference(key=ref_key(first_author, year), raw=raw, first_author=first_author, year=year,
                         title=title, doi=doi)
    first_author = raw.split(",")[0].strip()
    title = ""
    after = raw[ym.end():].lstrip(". ").strip()
    # APA 제목은 마침표로 끝난다. 제목 중간의 '?'는 이어지는 부제가 있을 수 있어 끊지 않는다.
    tm = re.match(r"(.+?)(?:\.\s+(?:In\s|https?://|[A-Z][\w&]*[\s,])|([?!])\s+(?:In\s|https?://)|\.?\s*$)", after)
    if tm:
        title = (tm.group(1) + (tm.group(2) or "")).strip()
    return Reference(key=ref_key(first_author, ym.group(1)), raw=raw, first_author=first_author,
                     year=ym.group(1), title=title, doi=doi)


def _split_reference_blocks(paras: list[str]) -> list[str]:
    """참고문헌 문단들을 항목 하나씩으로 나눈다.
    번호식은 [n] 앞에서 자르고, APA는 연도가 없는 조각을 앞 항목에 붙인다."""
    joined = " ".join(paras)
    if len(re.findall(r"(?:^|\s)\[\d{1,3}\]\s", " " + joined)) >= 2:
        return [x.strip() for x in re.split(r"(?:^|\s)(?=\[\d{1,3}\]\s)", joined) if x.strip()]
    entries: list[str] = []
    for text in paras:
        # PDF에서 여러 항목이 한 문단으로 붙은 경우: '. 성, 이니셜.' 앞에서 자른다
        pieces = re.split(r"(?<=\.)\s+(?=[A-Z][\w'’\-]+,\s(?:[A-Z]\.\s?)+[^()]{0,200}\(\d{4})", text)
        for piece in pieces:
            if entries and not YEAR_IN_REF.search(piece[:200]):
                entries[-1] += " " + piece
            else:
                entries.append(piece)
    return entries


def heuristic_role(sentence: Sentence) -> str:
    sec = sentence.section
    if re.search(r"가설|hypothes", sec, re.I):
        return "own_hypothesis"
    if re.search(r"방법|method|절차|참가자|participants", sec, re.I):
        return "own_method"
    if re.search(r"결과|result", sec, re.I):
        return "own_result"
    if OWN_FRAMING.search(sentence.text):
        return "other"
    if sentence.citations:
        return "prior_work"
    if re.search(r"서론|선행|배경|논의|introduction|related|background|discussion", sec, re.I):
        return "prior_work"
    return "other"


def _looks_like_reference(text: str) -> bool:
    t = text.strip()
    if len(t) > 1500 or len(t) < 25:
        return False
    if NUM_REF_START.match(t) and (ANY_YEAR.search(t) or DOI_RE.search(t)):
        return True
    return bool(REF_LIKE_START.match(t) and (YEAR_IN_REF.search(t[:400]) or YEAR_DOT.search(t[:400])))


def _find_reference_run(paras: list[tuple[str, str]]) -> tuple[int, int] | None:
    """참고문헌 제목이 없을 때: 참고문헌처럼 보이는 문단이 3개 이상 이어지는 가장 긴 구간 [start, end)."""
    best, cur_start = None, None
    for i, (_, text) in enumerate(paras + [("", "")]):
        if i < len(paras) and _looks_like_reference(text):
            cur_start = i if cur_start is None else cur_start
            continue
        if cur_start is not None:
            if i - cur_start >= 3 and (best is None or i - cur_start > best[1] - best[0]):
                best = (cur_start, i)
            cur_start = None
    return best


def extract(path: str | Path, role_classifier: Optional[Callable[[list[Sentence]], dict[str, str]]] = None) -> Extracted:
    blocks = read_blocks(path)
    body: list[tuple[str, str]] = []        # (section, text)
    ref_paras: list[str] = []
    section = "본문"
    in_refs = False
    for kind, text in blocks:
        if kind == "title":
            continue
        if kind == "heading":
            in_refs = bool(REF_HEADING.match(text))
            section = text
            continue
        (ref_paras.append(text) if in_refs else body.append((section, text)))

    references = [r for r in (parse_reference(e) for e in _split_reference_blocks(ref_paras)) if r]
    if len(references) < 3:
        # 참고문헌 제목이 없거나(부록 뒤에 바로 이어지는 경우 등) 못 읽었을 때: 참고문헌처럼 생긴 문단 구간을 찾는다
        run = _find_reference_run(body)
        if run:
            found = [r for r in (parse_reference(t) for _, t in body[run[0]:run[1]]) if r]
            if len(found) >= 3:
                references = found
                body = body[: run[0]] + body[run[1]:]

    sentences: list[Sentence] = []
    for para_idx, (sec, text) in enumerate(body, start=1):
        para_sents = [Sentence(id=f"p{para_idx}-s{i + 1}", section=sec, paragraph=para_idx, text=st,
                               citations=find_citations(st)) for i, st in enumerate(split_sentences(text))]
        has_cite = any(x.citations for x in para_sents)
        for x in para_sents:
            x.paragraph_has_citation = has_cite
        sentences.extend(para_sents)

    # 참고문헌이 저자-연도식뿐이면 본문의 [1] 같은 표기는 인용이 아니다(부록의 목록 번호, 코드 등)
    if references and not any(r.key.startswith("num|") for r in references):
        for x in sentences:
            x.citations = [c for c in x.citations if not c.author.startswith("#")]
    for para in {x.paragraph for x in sentences}:
        has = any(x.citations for x in sentences if x.paragraph == para)
        for x in sentences:
            if x.paragraph == para:
                x.paragraph_has_citation = has
    references = match_references([c for x in sentences for c in x.citations], references)

    roles: dict[str, str] = {}
    if role_classifier is not None:
        try:
            roles = role_classifier(sentences)
        except Exception:
            roles = {}
    for x in sentences:
        x.role = roles.get(x.id) or heuristic_role(x)  # type: ignore[assignment]
    return Extracted(filename=Path(path).name, sentences=sentences, references=references)


def cited_reference_keys(ex: Extracted) -> list[str]:
    keys: list[str] = []
    for s in ex.sentences:
        for c in s.citations:
            k = ref_key(c.author, c.year)
            if k not in keys:
                keys.append(k)
    return keys


def gap_sentences(ex: Extracted) -> list[Sentence]:
    """근거 공백: 서론·배경·논의의 선행연구 주장인데 같은 문단 어디에도 인용이 없는 문장."""
    out = []
    for s in ex.sentences:
        if s.role != "prior_work" or s.citations or s.paragraph_has_citation:
            continue
        if not re.search(r"서론|선행|배경|논의|introduction|related|background|discussion", s.section, re.I):
            continue
        if OWN_FRAMING.search(s.text):
            continue
        out.append(s)
    return out

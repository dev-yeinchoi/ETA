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
    r"^(초록|요약|서론|선행\s*연구|이론적\s*배경|배경|연구\s*가설|가설|연구\s*방법|방법|결과|논의|결론|"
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
    rf"({_SURNAME})(?:\s+(?:et\s+al\.?|(?:&|and)\s+{_SURNAME}))?\s+\((\d{{4}})[a-z]?\)"
)
DOI_RE = re.compile(r"10\.\d{4,9}/[^\s]+")
YEAR_IN_REF = re.compile(r"\((\d{4})[a-z]?\)")

_PROTECT = [
    (re.compile(r"\bet al\."), "et al§"),
    (re.compile(r"\b(e\.g|i\.e|cf|vs|Fig|pp|Vol|No)\."), r"\1§"),
    (re.compile(r"\b(H\d+[a-z]?)\."), r"\1§"),
    (re.compile(r"\b([A-Z])\.(?=\s?[A-Z]\.|\s[A-Z][a-z])"), r"\1§"),
]
SENT_SPLIT = re.compile(r"(?<=[.!?。])\s+")

OWN_FRAMING = re.compile(r"^(본\s*연구|이\s*연구|본\s*논문|이\s*논문|우리는|우리\s|we\s|this (study|paper)|in this (study|paper))", re.I)


class UnsupportedFile(ValueError):
    pass


def norm_name(name: str) -> str:
    s = unicodedata.normalize("NFKD", name)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z]", "", s.lower())


def ref_key(author: str, year: str) -> str:
    return f"{norm_name(author)}|{year}"


# ---------- 파일 읽기 ----------

def _is_heading_text(text: str) -> bool:
    t = text.strip()
    if not t or len(t) > 45:
        return False
    core = re.sub(r"^(\d+(\.\d+)*\.?|[IVX]+\.)\s*", "", t)
    return bool(REF_HEADING.match(t) or KNOWN_HEADINGS.match(core) or NUMBERED_HEADING.match(t) and not t.endswith("."))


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
        elif text:
            text += " " + line
        else:
            text = line
    return text


def _read_pdf(p: Path) -> list[tuple[str, str]]:
    import pymupdf

    doc = pymupdf.open(str(p))
    out: list[tuple[str, str]] = []
    total_chars = 0
    for page in doc:
        for block in page.get_text("blocks"):
            if block[6] != 0:  # 이미지 블록
                continue
            raw = block[4]
            lines = [ln for ln in raw.split("\n") if ln.strip()]
            if not lines:
                continue
            text = _join_lines(lines)
            total_chars += len(text)
            if len(lines) == 1 and _is_heading_text(text):
                out.append(("heading", text))
            else:
                out.append(("para", text))
    if total_chars < 200:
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
    for group in PAREN_GROUP.finditer(sentence):
        for part in group.group(1).split(";"):
            m = PAREN_PART.search(part)
            if m:
                key = ref_key(m.group(1), m.group(2))
                if key not in seen:
                    seen.add(key)
                    found.append(InTextCitation(author=m.group(1), year=m.group(2), raw=part.strip()))
    for m in NARRATIVE.finditer(sentence):
        key = ref_key(m.group(1), m.group(2))
        if key not in seen:
            seen.add(key)
            found.append(InTextCitation(author=m.group(1), year=m.group(2), raw=m.group(0)))
    return found


def parse_reference(raw: str) -> Optional[Reference]:
    ym = YEAR_IN_REF.search(raw)
    if not ym:
        return None
    first_author = raw.split(",")[0].strip()
    title = ""
    after = raw[ym.end():].lstrip(". ").strip()
    # APA 제목은 마침표로 끝난다. 제목 중간의 '?'는 이어지는 부제가 있을 수 있어 끊지 않는다.
    tm = re.match(r"(.+?)(?:\.\s+(?:In\s|https?://|[A-Z][\w&]*[\s,])|([?!])\s+(?:In\s|https?://)|\.?\s*$)", after)
    if tm:
        title = (tm.group(1) + (tm.group(2) or "")).strip()
    dm = DOI_RE.search(raw)
    doi = dm.group(0).rstrip(".,;") if dm else None
    return Reference(key=ref_key(first_author, ym.group(1)), raw=raw.strip(), first_author=first_author,
                     year=ym.group(1), title=title, doi=doi)


def _split_reference_blocks(paras: list[str]) -> list[str]:
    """PDF에서는 참고문헌 한 항목이 여러 블록으로 나뉠 수 있다. 연도가 없는 블록은 앞 항목에 붙인다."""
    entries: list[str] = []
    for text in paras:
        if entries and not YEAR_IN_REF.search(text[:200]):
            entries[-1] += " " + text
        else:
            entries.append(text)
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


def extract(path: str | Path, role_classifier: Optional[Callable[[list[Sentence]], dict[str, str]]] = None) -> Extracted:
    blocks = read_blocks(path)
    sentences: list[Sentence] = []
    ref_paras: list[str] = []
    section = "본문"
    in_refs = False
    para_idx = 0
    for kind, text in blocks:
        if kind == "title":
            continue
        if kind == "heading":
            in_refs = bool(REF_HEADING.match(text))
            section = text
            continue
        if in_refs:
            ref_paras.append(text)
            continue
        para_idx += 1
        sents = split_sentences(text)
        para_sents = []
        for i, st in enumerate(sents):
            para_sents.append(Sentence(id=f"p{para_idx}-s{i + 1}", section=section, paragraph=para_idx,
                                       text=st, citations=find_citations(st)))
        has_cite = any(s.citations for s in para_sents)
        for s in para_sents:
            s.paragraph_has_citation = has_cite
        sentences.extend(para_sents)

    references = [r for r in (parse_reference(e) for e in _split_reference_blocks(ref_paras)) if r]

    roles: dict[str, str] = {}
    if role_classifier is not None:
        try:
            roles = role_classifier(sentences)
        except Exception:
            roles = {}
    for s in sentences:
        s.role = roles.get(s.id) or heuristic_role(s)  # type: ignore[assignment]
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

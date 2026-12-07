"""데이터 형식. PRD '출력 데이터 스키마'를 따른다."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

Role = Literal["prior_work", "own_hypothesis", "own_method", "own_result", "other"]
Verdict = Literal["support", "partial", "not_support", "unverifiable"]
ClaimKind = Literal["causal", "associational", "descriptive"]
EvidenceType = Literal["experiment", "survey", "correlational", "case", "meta_analysis", "review", "theory"]
EvidenceSection = Literal["abstract", "introduction", "methods", "results", "discussion", "other"]


class InTextCitation(BaseModel):
    author: str          # 첫 저자 성
    year: str
    raw: str


class Sentence(BaseModel):
    id: str
    section: str
    paragraph: int
    text: str
    citations: list[InTextCitation] = Field(default_factory=list)
    role: Role = "other"
    paragraph_has_citation: bool = False


class Reference(BaseModel):
    key: str             # "zhang|2020"
    raw: str
    first_author: str
    year: str
    title: str = ""
    doi: Optional[str] = None


class Extracted(BaseModel):
    filename: str
    sentences: list[Sentence]
    references: list[Reference]

    @property
    def has_citations(self) -> bool:
        return any(s.citations for s in self.sentences)


class Work(BaseModel):
    """참고문헌 한 편을 OpenAlex로 찾은 결과."""
    ref_key: str
    status: Literal["ok", "not_found", "title_mismatch", "no_oa", "download_failed", "no_text"]
    openalex_id: Optional[str] = None
    doi: Optional[str] = None
    title: str = ""
    year: Optional[int] = None
    authors: list[str] = Field(default_factory=list)
    is_retracted: bool = False
    pdf_url: Optional[str] = None
    pdf_path: Optional[str] = None
    version: Optional[Literal["arxiv", "publisher", "repository"]] = None
    abstract: str = ""


class LLMJudgment(BaseModel):
    """판정 프롬프트에 대한 모델 출력. 페이지는 넣지 않는다."""
    verdict: Literal["support", "partial", "not_support"]
    evidence_quote: str
    secondary_citation: bool
    claim_kind: ClaimKind
    claim_hedged: bool
    evidence_type: EvidenceType
    evidence_section: EvidenceSection
    evidence_hedged: bool
    generalization_gap: bool
    reason: str
    limitation: str
    suggested_sentence: str


class Judgment(BaseModel):
    """주장-인용 쌍 하나의 최종 결과."""
    claim_id: str
    section: str
    claim_text: str
    citation: InTextCitation
    ref_key: str
    work_title: str = ""
    doi: Optional[str] = None
    source_version: Optional[str] = None
    retracted: bool = False
    verdict: Verdict
    evidence_basis: Optional[Literal["fulltext", "abstract"]] = None   # 원문 대조 / 초록 기준
    evidence_quote: str = ""
    evidence_section: Optional[str] = None
    secondary_citation: bool = False
    page: Optional[int] = None
    quote_verified: bool = False
    first_try_verified: Optional[bool] = None
    claim_kind: Optional[str] = None
    evidence_type: Optional[str] = None
    overclaim_flags: list[str] = Field(default_factory=list)
    reason: str = ""
    limitation: str = ""
    suggested_sentence: str = ""
    abstract: str = ""
    user_confirmed: bool = False


class Recommendation(BaseModel):
    openalex_id: str
    title: str
    authors: list[str] = Field(default_factory=list)
    year: Optional[int] = None
    cited_by_count: int = 0
    open_access: bool = False
    doi: Optional[str] = None
    why: str = ""
    suggested_sentence: str = ""


class ClaimRecommendations(BaseModel):
    claim_id: str
    claim_text: str
    reason_needed: Literal["no_citation", "not_support", "unverifiable", "gap"]
    recommendations: list[Recommendation] = Field(default_factory=list)


class VerdictChange(BaseModel):
    old_claim: str
    new_claim: str
    ref_key: str
    old_verdict: str
    new_verdict: str
    direction: Literal["down", "up"]


class Result(BaseModel):
    """한 번의 분석 결과 전체. JSON으로 저장/불러오기한다."""
    filename: str
    model: str = ""
    extracted: Extracted
    works: list[Work] = Field(default_factory=list)
    judgments: list[Judgment] = Field(default_factory=list)
    recommendations: list[ClaimRecommendations] = Field(default_factory=list)
    changes: list[VerdictChange] = Field(default_factory=list)
    compared_with: Optional[str] = None
    strictness: str = "standard"        # 판정 기준: standard(표준) | lenient(관대)

// eta/schema.py 와 같은 형식
export type Verdict = "support" | "partial" | "not_support" | "unverifiable";

export interface InTextCitation { author: string; year: string; raw: string }
export interface Sentence {
  id: string; section: string; paragraph: number; text: string;
  citations: InTextCitation[]; role: string; paragraph_has_citation: boolean;
}
export interface Reference { key: string; raw: string; first_author: string; year: string; title: string; doi?: string | null }
export interface Extracted { filename: string; sentences: Sentence[]; references: Reference[] }
export interface Work {
  ref_key: string; status: string; openalex_id?: string | null; doi?: string | null; title: string;
  year?: number | null; authors: string[]; is_retracted: boolean; pdf_url?: string | null;
  pdf_path?: string | null; version?: string | null; abstract: string;
}
export interface Judgment {
  claim_id: string; section: string; claim_text: string; citation: InTextCitation; ref_key: string;
  work_title: string; doi?: string | null; source_version?: string | null; retracted: boolean;
  verdict: Verdict; evidence_quote: string; evidence_section?: string | null; secondary_citation: boolean;
  page?: number | null; quote_verified: boolean; first_try_verified?: boolean | null;
  claim_kind?: string | null; evidence_type?: string | null; overclaim_flags: string[];
  reason: string; limitation: string; suggested_sentence: string; abstract: string; user_confirmed: boolean;
}
export interface Recommendation {
  openalex_id: string; title: string; authors: string[]; year?: number | null; cited_by_count: number;
  open_access: boolean; doi?: string | null; why: string; suggested_sentence: string;
}
export interface ClaimRecommendations {
  claim_id: string; claim_text: string; reason_needed: "no_citation" | "not_support" | "unverifiable" | "gap";
  recommendations: Recommendation[];
}
export interface VerdictChange {
  old_claim: string; new_claim: string; ref_key: string; old_verdict: Verdict; new_verdict: Verdict; direction: "down" | "up";
}
export interface Result {
  filename: string; model: string; extracted: Extracted; works: Work[]; judgments: Judgment[];
  recommendations: ClaimRecommendations[]; changes: VerdictChange[]; compared_with?: string | null;
}
export interface Metrics {
  has_citations: boolean; n_cited_claims: number; n_judgeable_claims: number; n_supported_claims: number;
  support_rate: number | null; show_rate: boolean; coverage: number; verdict_dist: Record<Verdict, number>;
  n_pairs: number; n_overclaim: number; n_secondary: number; n_retracted: number; n_gaps: number;
  n_works: number; n_works_with_pdf: number; oa_rate: number | null;
  section_dist: Record<string, Record<Verdict, number>>; sole_support: Record<string, number>;
  n_recommend_needed: number; first_try_verified_rate: number | null;
  gaps: { id: string; section: string; text: string }[];
}

export const VERDICTS: Verdict[] = ["support", "partial", "not_support", "unverifiable"];
export const VERDICT_KO: Record<Verdict, string> = {
  support: "지지", partial: "부분 지지", not_support: "지지 안 함", unverifiable: "확인 불가",
};
export const FLAG_KO: Record<string, string> = {
  causal: "인과 과장 — 주장은 인과 표현인데 근거는 비실험 연구",
  generalization: "일반화 과장 — 주장 대상이 근거의 표본·맥락보다 넓음",
  certainty: "확신 과장 — 근거는 유보적인데 주장은 단정",
};
export const VERSION_KO: Record<string, string> = { arxiv: "arXiv 판본", publisher: "출판본", repository: "기관 저장소 판본" };
export const REASON_KO: Record<string, string> = { no_citation: "인용 없음", not_support: "지지 안 함", unverifiable: "확인 불가", gap: "근거 공백" };

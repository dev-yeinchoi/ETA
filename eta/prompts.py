"""프롬프트 문자열. PRD '구현 지침 > Gemini 프롬프트 초안'을 따른다.

프롬프트를 바꾸면 PROMPT_VERSION을 올린다(판정 캐시 키에 들어간다).
"""

PROMPT_VERSION = "2026-12-07.4"

ROLE_PROMPT = """아래는 연구 원고의 문장 목록이다. 각 문장의 역할을 하나만 고른다.
- prior_work: 선행연구나 일반적 사실에 대한 주장
- own_hypothesis: 이 연구의 가설이나 연구 질문
- own_method: 이 연구의 방법
- own_result: 이 연구의 결과
- other: 그 외(연결 문장, 구성 안내, 이 연구의 목적 소개)
모든 문장에 대해 [{{"sentence_id": ..., "role": ...}}] 형식으로만 출력한다.

[문장 목록]
{sentences}
"""

JUDGE_PROMPT = """너는 연구 원고의 인용을 검증하는 조교다. [주장]이 [인용 논문 원문]에 의해 뒷받침되는지 판정하라.

규칙:
- evidence_quote는 원문에서 글자 그대로 복사한다. 바꿔 쓰거나 줄이거나 번역하지 않는다. 1~3문장. [[페이지 n]] 표시는 넣지 않는다.
- 근거는 인용 논문 자신의 초록·결과·논의에서 찾는다. 그 문장 안에 다른 문헌 인용([12], (Kim, 2019) 등)이 있거나 다른 연구를 요약한 문장이면 secondary_citation=true.
- 문장에 인용이 여러 개 달려 있으면([같은 문장의 다른 인용] 참고), 먼저 이 논문이 문장의 어느 부분을 뒷받침하려고 인용됐는지 판단하고 그 부분만 기준으로 판정한다. 이 논문 하나가 문장 전체를 혼자 뒷받침할 필요는 없다.
{verdict_rules}
- secondary_citation=true인 구절만으로는 support를 주지 않는다.
- 근거를 못 찾으면 not_support, evidence_quote는 빈 문자열. 결과가 반대이면 반대 결과를 보여주는 원문 구절을 evidence_quote에 넣는다.
- claim_kind: causal | associational | descriptive
- claim_hedged: 주장이 유보 표현(~할 수 있다, ~가 시사된다)이면 true
- evidence_type: experiment | survey | correlational | case | meta_analysis | review | theory (인용 논문의 연구 설계)
- evidence_section: abstract | introduction | methods | results | discussion | other (evidence_quote가 나온 곳)
- evidence_hedged: 근거의 핵심 결과 자체가 유보 표현(may, suggest, seemingly 등)으로 쓰였으면 true. 배경 설명의 유보 표현은 해당하지 않는다
- generalization_gap: 주장의 대상이 근거의 표본·과제·분야와 실질적으로 다를 때만 true (예: 대학생 40명 실험 → "사용자는"). 표현이 조금 더 일반적인 정도는 false
- reason, limitation: 한국어 한 문장씩
- suggested_sentence: verdict에 맞는 강도로 주장을 다시 쓴 한국어 문장. 끝에 원고의 인용 표기 {cite_mark}를 그대로 붙인다.
- 페이지 번호는 쓰지 않는다.
- reason, limitation, suggested_sentence에 긴 대시(U+2014, U+2013)를 쓰지 않는다.
{basis_note}{retry_note}
[주장] {claim}
[주장 섹션] {section}
[인용] {cite_mark} → {authors}, {year}, {title}
[같은 문장의 다른 인용] {others}
[{source_label}]
{source}
"""

ABSTRACT_NOTE = """- 이 논문은 원문을 구하지 못해 초록만 있다. evidence_quote는 초록에서 글자 그대로 복사한다. 초록에 해당 내용이 없으면 not_support로 하고 evidence_quote를 비운다(본문에 있을 수 있으므로 이 경우는 '판단 불가'로 처리된다).
"""

RETRY_NOTE = """
주의: 직전 응답의 evidence_quote가 원문에 그대로 존재하지 않았다. 이번에는 원문에서 한 글자도 바꾸지 말고 복사하라.
"""

QUERY_PROMPT = """아래 [주장]을 뒷받침할 선행연구를 찾기 위한 영어 학술 검색어 3개를 만든다.
각 검색어는 주장의 핵심 변수 2~3개를 담은 3~6단어다. ["...", "...", "..."] 형식으로만 출력한다.

[주장] {claim}
"""

RANK_PROMPT = """아래 [후보]는 OpenAlex 검색 결과다. [주장]을 가장 직접 뒷받침할 논문을 최대 3편 고른다.
- 반드시 후보의 openalex_id만 쓴다. 후보에 없는 논문을 만들지 않는다.
- 주장과 같은 변수 관계를 다루고 경험적 근거를 제시하는 논문을 우선한다.
- 근거로 쓸 수 없는 후보(주제만 비슷하거나, 주장과 다른 대상·맥락만 다루는 논문)는 고르지 않는다. 고를 것이 없으면 빈 목록을 낸다.
- why와 suggested_sentence에 긴 대시(U+2014, U+2013)를 쓰지 않는다.
- 각 논문에 why(한국어 한 문장: 이 논문의 어떤 결과가 주장을 뒷받침하는지)와 suggested_sentence(그 논문으로 뒷받침되는 강도로 쓴 한국어 문장, 끝에 후보에 적힌 '인용 표기'를 그대로 붙임)를 붙인다.
- 적합한 후보가 3편보다 적으면 있는 만큼만 낸다.
출력: [{{"openalex_id": ..., "why": ..., "suggested_sentence": ...}}]

[주장] {claim}
[후보]
{candidates}
"""


# 판정 기준. 'standard'는 기본, 'lenient'는 지지를 넓게 인정한다(데모 등).
VERDICT_RULES = {
    "standard": """- verdict:
  support = 근거가 (이 논문이 맡은) 주장의 대상과 방향을 포함하고, 범위 차이가 있어도 사소함
  partial = 방향은 같지만, 심사위원이 "이 인용만으로는 이렇게 쓸 수 없다"고 지적할 만한 실질적 차이(다른 표본·분야, 상관을 인과로, 일부 결과를 전체로)가 있음
  not_support = 관련 구절이 없거나, 결과가 반대이거나, 다른 대상
- "흔히", "최근", "여러 연구에서", "~할 수 있다" 같은 표현 차이나 사소한 범위 차이만으로 partial을 주지 않는다.
- 한 문장에 독립된 주장이 여러 개이고 이 논문이 모두를 뒷받침하려고 인용됐다면, 가장 약하게 뒷받침되는 부분으로 판정한다.""",
    "lenient": """- verdict:
  support = 근거가 (이 논문이 맡은) 주장의 핵심 방향을 뒷받침함. 표본, 분야, 범위, 표현, 인과 강도의 차이는 limitation에 적되 판정은 support로 둔다
  partial = 이 논문이 맡은 주장 가운데 핵심 내용의 일부에만 근거가 있고 나머지 핵심 내용은 다루지 않음
  not_support = 관련 구절이 없거나, 결과가 반대이거나, 다른 대상
- 범위나 강도의 차이는 판정을 낮추는 이유가 아니라 limitation과 과장 경고(generalization_gap 등)로 알려준다.
- 한 문장에 독립된 주장이 여러 개이고 이 논문이 모두를 뒷받침하려고 인용됐다면, 그중 핵심 주장을 기준으로 판정한다.""",
}
STRICTNESS_KO = {"standard": "표준", "lenient": "관대"}

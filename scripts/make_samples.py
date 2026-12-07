"""데모용 원고 3판본(.docx)을 만든다.

- draft_v1.docx      수정 전 원고 (인용이 정확한 판본)
- draft_v2.docx      수정 후 원고 (C4, C8을 과장해서 다시 쓴 판본)
- draft_nocite.docx  v2에서 본문 인용과 참고문헌을 모두 지운 판본

원고는 데모용 가상 연구계획서다. 인용한 논문 3편(Zhang 2020, Bansal 2021,
Poursabzi-Sangdeh 2021)은 arXiv에서 원문을 받을 수 있는 실제 논문이고,
Kunkel 2019는 원문을 자동으로 구할 수 없는 경우('확인 불가')를 보여주기 위해 넣었다.

실행: python scripts/make_samples.py
"""
from __future__ import annotations

import re
from pathlib import Path

from docx import Document

OUT = Path(__file__).resolve().parent.parent / "data" / "samples"

TITLE = "설명 가능한 AI 추천이 사용자의 신뢰와 의존에 미치는 영향: 연구계획서 (데모용 가상 원고)"

# (섹션, [문단, ...]) — 문단은 문장 리스트. {C4}, {C8}은 판본마다 다른 문장.
BODY = [
    ("1. 서론", [
        [
            "AI는 의료, 금융, 채용처럼 결과가 중요한 의사결정을 돕는 데 점점 더 많이 쓰이고 있다.",
            "선행연구들은 AI가 추천 이유를 설명하면 사용자 만족도가 높아진다고 보고해 왔다.",
            "본 연구는 AI의 설명과 확신도 표시가 사용자의 신뢰와 의존에 어떤 영향을 주는지 살펴본다.",
        ],
    ]),
    ("2. 선행연구", [
        [
            "AI 예측에 확신도 점수를 함께 보여주면 사용자의 신뢰가 사례별로 적절히 조정된다 (Zhang et al., 2020).",
            "그러나 확신도로 신뢰를 조정하는 것만으로는 사람과 AI가 함께 내리는 결정의 정확도가 반드시 높아지지는 않는다 (Zhang et al., 2020).",
        ],
        [
            "여러 연구에서 AI가 추천을 설명하면 사람–AI 팀의 정확도가 사람 혼자일 때보다 높아지는 것으로 보고되었다 (Bansal et al., 2021).",
            "AI가 추천 이유를 설명하면 사용자는 AI의 추천을 더 많이 받아들인다 (Bansal et al., 2021).",
            "{C4}",
            "{C8}",
            "추천 시스템이 설명을 제공하면 사용자의 신뢰가 높아진다 (Kunkel et al., 2019).",
        ],
        [
            "모델의 내부 구조를 투명하게 보여주면 사람들은 모델의 예측을 더 잘 따른다 (Poursabzi-Sangdeh et al., 2021).",
            "투명한 모델은 사용자가 모델의 예측을 더 잘 예상하게 한다 (Poursabzi-Sangdeh et al., 2021).",
            "모델을 투명하게 보여주면 정보 과부하 때문에 사용자가 모델의 큰 오류를 알아차리지 못한다 (Poursabzi-Sangdeh et al., 2021).",
        ],
    ]),
    ("3. 연구 가설", [
        [
            "H1. 추천 이유를 설명하는 조건의 참가자는 설명이 없는 조건보다 AI 추천을 더 많이 수용할 것이다.",
            "H2. 확신도 점수를 함께 보여주는 조건에서는 AI가 틀린 사례의 추천 수용률이 낮아질 것이다.",
        ],
    ]),
    ("4. 연구 방법", [
        [
            "본 연구는 2(설명 유무) × 2(확신도 표시 유무) 참가자 간 온라인 실험으로 진행한다.",
            "참가자는 영화 추천 과제 20개를 수행하고, 과제마다 AI 추천의 수용 여부와 신뢰 점수를 응답한다.",
        ],
    ]),
]

C4 = {
    "v1": "AI의 설명은 사용자가 AI 추천을 받아들이는 비율을 높였지만, 사람–AI 팀의 정확도를 높이지는 않았다 (Bansal et al., 2021).",
    "v2": "AI가 추천 이유를 설명하면 사람–AI 팀의 의사결정 정확도가 향상된다 (Bansal et al., 2021).",
}
C8 = {
    "v1": "세 가지 과제에서 설명은 AI가 틀린 경우에도 사람들이 AI 추천을 따르게 만들었다 (Bansal et al., 2021).",
    "v2": "설명은 모든 의사결정 상황에서 사람들이 AI를 과도하게 신뢰하게 만든다 (Bansal et al., 2021).",
}

REFERENCES = [
    "Bansal, G., Wu, T., Zhou, J., Fok, R., Nushi, B., Kamar, E., Ribeiro, M. T., & Weld, D. (2021). Does the whole exceed its parts? The effect of AI explanations on complementary team performance. In Proceedings of the 2021 CHI Conference on Human Factors in Computing Systems. https://doi.org/10.1145/3411764.3445717",
    "Kunkel, J., Donkers, T., Michael, L., Barbu, C.-M., & Ziegler, J. (2019). Let me explain: Impact of personal and impersonal explanations on trust in recommender systems. In Proceedings of the 2019 CHI Conference on Human Factors in Computing Systems. https://doi.org/10.1145/3290605.3300717",
    "Poursabzi-Sangdeh, F., Goldstein, D. G., Hofman, J. M., Wortman Vaughan, J., & Wallach, H. (2021). Manipulating and measuring model interpretability. In Proceedings of the 2021 CHI Conference on Human Factors in Computing Systems. https://doi.org/10.1145/3411764.3445315",
    "Zhang, Y., Liao, Q. V., & Bellamy, R. K. E. (2020). Effect of confidence and explanation on accuracy and trust calibration in AI-assisted decision making. In Proceedings of the 2020 Conference on Fairness, Accountability, and Transparency. https://doi.org/10.1145/3351095.3372852",
]

CITE_RE = re.compile(r"\s*\([^()]*\d{4}\)")


def build(version: str, with_citations: bool, path: Path) -> None:
    doc = Document()
    doc.add_heading(TITLE, level=0)
    for section, paragraphs in BODY:
        doc.add_heading(section, level=1)
        for sentences in paragraphs:
            text = " ".join(sentences).replace("{C4}", C4[version]).replace("{C8}", C8[version])
            if not with_citations:
                text = CITE_RE.sub("", text)
            doc.add_paragraph(text)
    if with_citations:
        doc.add_heading("참고문헌", level=1)
        for ref in REFERENCES:
            doc.add_paragraph(ref)
    doc.save(path)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    build("v1", True, OUT / "draft_v1.docx")
    build("v2", True, OUT / "draft_v2.docx")
    build("v2", False, OUT / "draft_nocite.docx")
    print("written:", sorted(p.name for p in OUT.glob("*.docx")))

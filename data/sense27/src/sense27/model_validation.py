"""공개 생산 통계로 검증한 과거 오차를 근거 카드에서 읽어 답한다."""
from __future__ import annotations

from . import agent_views


def answer_validation(turn):
    result = turn.call("get_evidence", ids=["E-JP-221", "E-JP-222", "E-JP-005"])
    if "error" in result:
        return agent_views.render("get_evidence", result)

    cards = [card for card in result["cards"] if "error" not in card]
    if not cards:
        return "과거 성능의 근거 카드를 조회할 수 없습니다."

    answer = (
        "일본 내 에어컨 생산 실적과 비교한 오차율이며, 작을수록 정확합니다. "
        "선구매 기간에는 절대오차 합을 실적 합으로 나눈 물량 가중 오차율(WAPE)을 썼습니다. "
        "연간 기준선 검증에서는 월별 절대백분율오차의 평균(MAPE)을 썼습니다.\n\n"
        + agent_views.cards(result)
    )
    # 첫 번째로 조회된 평가 카드가 사용한 통계와 검증 범위를 함께 제공한다.
    if cards[0].get("notes"):
        answer += "\n\n" + cards[0]["notes"]
    if len(cards) != len(result["cards"]):
        answer += " 일부 근거 카드를 조회할 수 없어 해당 비교는 생략했습니다."
    return answer

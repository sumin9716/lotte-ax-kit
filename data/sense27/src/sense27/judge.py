"""② 판정 도구 — 최근 실적은 어느 시나리오에 가깝고, 그래서 지금 무엇을 해야 하는가.

**미구현 상태다. Codex 세션 S2가 채운다.** 규칙은 docs/03_아키텍처.md 4절, 합격 기준은 tests/contract/test_judge_contract.py.
관측값은 signals.observed()를, 시나리오 경로는 forecast.run()을 그대로 쓴다. 이 파일에서 통계를 다시 계산하지 않는다.

원칙
- 관측되는 두 가정(remaining_excess_rate, domestic_share_up)은 시나리오 파일의 값이 아니라 그 시점의 관측값
  (signals.observed()["excess"]의 sales_excess_rate_last3, domestic_share)을 허용 범위로 잘라 쓴다.
  사용자가 changes로 값을 주면 그 값이 우선한다. 그래야 과거 시점 재생이 '그때 알던 것'만으로 판정한다.
- 구분되지 않는 것을 구분된 것처럼 말하지 않는다. 반동의 여부·시점·속도는 2027년 4월 이후 실적이 나오기 전에는
  어떤 시나리오와도 양립한다. 그 경우 '가장 가까운 시나리오'를 하나로 고르지 않고 묶음으로 돌려준다.
- 발주시차는 사용자가 준 값만 쓴다. 없으면 판정을 내리지 않고 needs에 "lead_months"를 넣는다.
- 판정 라벨은 ACTIONS 세 가지뿐이다.
"""
from __future__ import annotations

ACTIONS = ("앞당김", "유지", "축소")
_TODO = "② 판정 도구 미구현 — docs/03_아키텍처.md 4절과 tests/contract/를 보고 구현한다 (Codex S2)"


def now(lead_months: int | None = None, as_of: str | None = None, changes: list[dict] | None = None) -> dict:
    """현재(또는 as_of 시점) 판정.

    인자
      lead_months  소재 발주시차(개월, 0~3). 사용자가 준 값만
      as_of        "YYYY-MM". 그 달까지의 실적만 쓴다(과거 시점 재생). None이면 최신
      changes      모든 시나리오에 공통으로 적용할 조건 변경(예: 판정 폭, 일본 내 생산 몫)

    반환
      as_of              signals.observed()의 as_of 그대로
      order_month        판정 대상 발주 달 = 최신 실적 달 + 공표 시차 (지금 실제로 발주하는 달)
      observed           signals.observed(as_of) 결과 전체
      axes               가정 축별 판별 상태 [{"param", "label", "status": "관측으로 좁혀짐"|"구분 불가",
                           "observed_hint": 관측에서 읽히는 값 또는 None, "distinguishable_from": 실적이 나오는 달 또는 None}]
      scenarios          [{"id", "label", "compatible": 관측과 양립하는가, "distance": 관측 가능한 축에서의 거리,
                           "action_now": ACTIONS 중 하나 또는 None, "window_index": 판정에 쓴 3개월 평균 ABS 지수 또는 None,
                           "reduce_order_from": '축소'가 처음 나오는 발주 달 또는 None}]
      indistinguishable  지금 실적으로 서로 구분되지 않는 시나리오 id 묶음의 리스트 [[id, id, ...], ...]
      distinguishable_from  [{"pair": [id, id], "first_diff_month": 두 경로가 판정 폭 넘게 벌어지는 첫 달,
                              "data_available": 그 달 생산 실적이 공표되는 달}]
      lead_months        입력값 그대로
      needs              빠진 입력 목록. lead_months가 None이면 ["lead_months"]
      decision           {"now": ACTIONS 중 하나 | "갈림" | None, "basis": 한 문장,
                          "agreed_by": 같은 판정을 낸 시나리오 id}
      evidence, notes
    """
    raise NotImplementedError(_TODO)


def replay(start: str, end: str, lead_months: int) -> dict:
    """start~end의 달마다 as_of를 옮겨 가며 now()를 불러, 판정이 언제 바뀌었는지 보여 준다.

    반환
      steps    [{"as_of": "YYYY-MM", "production_index": 최근 3개월 지수, "reading": 평년 범위 판독,
                 "decision": now()의 decision["now"]}]
      changes  판정이 바뀐 달 [{"as_of", "from", "to"}]
    """
    raise NotImplementedError(_TODO)

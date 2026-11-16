---
name: add-signal
description: 새 예측 신호(외부 지표, 재고, 프로모션 등)를 사다리의 한 단계로 추가하고 과거 검증으로 효과를 확인할 때 쓴다.
---
1. 신호가 원점 시점에 알 수 있는 정보인지 먼저 확인한다(발표월·작성월 ≤ 원점). 아니면 멈추고 알린다.
2. kit/models.py의 forecast_ladder에서 '+수주잔량' 다음(또는 알맞은 자리)에 새 열 '+신호이름'을 추가한다.
   앞 단계 값을 출발점으로 하고, 신호가 없는 계열은 앞 단계 값을 그대로 둔다. STEPS와 STEP_NOTES에도 추가한다.
3. `scripts/py scripts/run_pipeline.py ...`로 사다리 표를 다시 만들고, 전후 WAPE·Bias와 `kit.backtest.step_gain`으로 나빠진 묶음을 보여 준다.
4. 전체 오차가 줄지 않으면 추가를 되돌리고 결과만 기록한다(발표의 '시도했지만 효과 없던 것').
5. `scripts/py -m pytest -q tests`와 `/leak-test`가 통과하는지 확인한다.

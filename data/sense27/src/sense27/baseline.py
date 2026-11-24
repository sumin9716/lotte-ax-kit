"""평년 기준선: 급증 이전 연도의 동월 평균. 집계만 한다(가정 없음).

- 기준 연도는 2021~2024. 출하 급증이 2025년 9월에 시작됐으므로 2025년은 기준선에 넣지 않고 백테스트에 쓴다.
- 여기 있는 숫자는 근거 카드 E-JP-005, E-JP-007과 같아야 한다(tests/test_data.py가 대조).
"""
from __future__ import annotations

import statistics as st

from . import series

BASE_YEARS = (2021, 2022, 2023, 2024)
NOISE_YEARS = (2021, 2022, 2023, 2024, 2025)


def monthly(measure: str = "production", years: tuple[int, ...] = BASE_YEARS) -> dict[int, float]:
    """{월(1~12): 기준 연도들의 동월 평균}"""
    data = series.meti(measure)
    return {m: st.mean(data[(y, m)] for y in years) for m in range(1, 13)}


def value(key: tuple[int, int], measure: str = "production") -> float:
    return monthly(measure)[key[1]]


def backtest(year: int = 2025, measure: str = "production") -> dict:
    """기준선으로 한 해의 월별 값을 맞혔을 때의 평균 절대 백분율 오차(%)."""
    data = series.meti(measure)
    base = monthly(measure, tuple(y for y in BASE_YEARS if y < year))
    actual = [data[(year, m)] for m in range(1, 13)]
    mape = lambda pred: round(st.mean(abs(p - a) / a for p, a in zip(pred, actual)) * 100, 2)
    return {"year": year, "measure": measure, "months": 12,
            "same_month_mean": mape([base[m] for m in range(1, 13)]),
            "seasonal_naive": mape([data[(year - 1, m)] for m in range(1, 13)])}


def noise(measure: str = "production", window: int = 3, years: tuple[int, ...] = NOISE_YEARS) -> dict:
    """평년 안에서의 흔들림: 한 해의 window개월 합계가 나머지 연도 같은 구간 평균에서 벗어난 폭(%)의 분포.

    신호를 '평년 범위 밖'이라고 부르려면 이 범위(p10~p90)를 넘어야 한다.
    """
    data = series.meti(measure)
    dev = []
    for y in years:
        for m in range(window, 13):
            total = lambda yy: sum(data[(yy, mm)] for mm in range(m - window + 1, m + 1))
            dev.append(total(y) / st.mean(total(yy) for yy in years if yy != y) * 100 - 100)
    dev.sort()
    q = lambda p: round(dev[int(round(p * (len(dev) - 1)))], 1)
    absdev = sorted(abs(x) for x in dev)
    return {"measure": measure, "window": window, "n": len(dev), "p10": q(0.1), "p50": q(0.5), "p90": q(0.9),
            "abs_p90": round(absdev[int(round(0.9 * (len(absdev) - 1)))], 1), "max_abs": round(absdev[-1], 1),
            "over_10pct": sum(x > 10 for x in absdev)}

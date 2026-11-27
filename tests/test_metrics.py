"""오차 지표(kit.core)와 외부 지표 시점 처리(kit.indicators)를 작은 합성 자료로 확인한다."""
import math

import pandas as pd
import pytest

from kit.core import P, Tables, bias, coverage, md_table, wape
from kit.indicators import known_at, publication_lag


def test_wape_weights_errors_by_actual_volume():
    # |110-100| + |40-50| = 20, 실적 합 150
    assert wape([110, 40], [100, 50]) == pytest.approx(20 / 150)
    assert math.isnan(wape([1, 2], [0, 0]))


def test_bias_sign_shows_over_forecast():
    assert bias([110, 60], [100, 50]) == pytest.approx(20 / 150)
    assert bias([90, 40], [100, 50]) == pytest.approx(-20 / 150)
    assert math.isnan(bias([1], [0]))


def test_coverage_counts_interval_bounds_as_inside():
    assert coverage([0, 0, 0, 0], [10, 10, 10, 10], [0, 10, 5, 11]) == pytest.approx(0.75)
    assert math.isnan(coverage([], [], []))


def test_md_table_escapes_pipes_and_blanks_missing_values():
    df = pd.DataFrame({"이름": ["a|b", None], "값": [1234.5, float("nan")]})
    lines = md_table(df).splitlines()
    assert lines[0] == "| 이름 | 값 |"
    assert lines[2] == "| a\\|b | 1,234.5 |"
    assert lines[3] == "|  |  |"
    assert md_table(pd.DataFrame()) == "(빈 표)"


def _indicators() -> Tables:
    rows = [
        # 지표, 기준월, 값, 발표월
        ("생산지수", "2026-01", 100.0, "2026-02"),
        ("생산지수", "2026-02", 101.0, "2026-03"),
        ("생산지수", "2026-03", 102.0, "2026-05"),  # 늦게 발표된 달
        ("출하지수", "2026-01", 90.0, "2026-01"),
    ]
    df = pd.DataFrame(rows, columns=["지표", "기준월", "값", "발표월"])
    for c in ("기준월", "발표월"):
        df[c] = df[c].map(P)
    return Tables(indicators=df)


def test_known_at_keeps_only_values_published_by_the_origin():
    wide = known_at(_indicators(), "2026-03")
    assert list(wide.index) == [P("2026-01"), P("2026-02")]
    assert wide.loc[P("2026-02"), "생산지수"] == 101.0
    assert P("2026-03") not in wide.index  # 2026-05에 발표돼 원점 2026-03에는 알 수 없다


def test_publication_lag_takes_the_longest_delay_per_indicator():
    lag = publication_lag(_indicators())
    assert lag["생산지수"] == 2
    assert lag["출하지수"] == 0

"""발주월의 ABS 톤수를 발주시차만큼 뒤의 생산월과 대조한다."""

import pytest

from sense27 import forecast, series


SCENARIO = "B_fast_from_april"


@pytest.mark.parametrize(("lead_months", "kg_per_unit"), [(1, 1.5), (2, 3.0), (3, 2.0)])
def test_order_month_tonnes_match_later_production(lead_months, kg_per_unit):
    result = forecast.run(SCENARIO, lead_months=lead_months, kg_per_unit=kg_per_unit)
    path = forecast.path(SCENARIO)
    production = dict(zip(path["months"], path["production"]))

    expected = []
    for order_month in result["months"]:
        production_month = series.shift(series.parse_ym(order_month), lead_months)
        expected.append(production[series.ym(production_month)] * kg_per_unit / 1000)

    assert result["abs_tonnes"] == pytest.approx(expected)


def test_lead_without_kg_per_unit_returns_index_only():
    result = forecast.run(SCENARIO, lead_months=2)
    assert result["abs_index"] is not None
    assert result["abs_tonnes"] is None

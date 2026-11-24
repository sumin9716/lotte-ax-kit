from urllib.parse import parse_qs, urlsplit

import pytest

from sense27 import tools
from sense27.agent_app import Conversation


@pytest.mark.parametrize("question, month, facts", [
    ("2024년 7월 생산과 판매는?", "2024-07", {"jp_production": "298,718대", "jp_sales": "879,924대"}),
    ("2025년 4월 생산/재고", "2025-04", {"jp_production": "331,977대", "jp_inventory": "831,226대"}),
])
def test_exact_month_keeps_every_requested_measure(question, month, facts):
    reply = Conversation().ask(question)
    calls = reply["trace"]
    assert {t["tool"] for t in calls} == {"lookup_series"}
    assert [t["args"] for t in calls] == [
        {"series_name": name, "start": month, "end": month} for name in facts]
    assert all(value in reply["answer"] for value in facts.values())


def test_abs_exports_separates_japan_and_world_and_uses_the_annual_sources():
    reply = Conversation().ask("2023년 ABS 수출")
    results = [call["result"] for call in reply["trace"]]
    assert [r["partner"] for r in results] == ["World", "Japan"]
    assert [r["period_summary"]["total"] for r in results] == pytest.approx([1056635354.67, 16741270], abs=0.01)
    for result, code in zip(results, ["0", "392"]):
        summary = result["period_summary"]
        assert summary["complete"] and summary["reported_months"] == 12
        url = urlsplit(summary["annual_source_url"])
        assert "/C/A/" in url.path
        assert parse_qs(url.query)["period"] == ["2023"] and parse_qs(url.query)["partnerCode"] == [code]
    assert "1,056,635,354.67kg" in reply["answer"] and "16,741.27톤" in reply["answer"]
    japan_only = Conversation().ask("2023년 한국의 대일 ABS 수출은 몇 톤?")
    call, = japan_only["trace"]
    assert call["args"]["partner"] == "Japan"
    assert call["result"]["period_summary"]["total_tonnes"] == 16741.27
    assert "16,741.27톤" in japan_only["answer"]


@pytest.mark.parametrize("year, reported", [(2019, 3), (2020, 0), (2026, 9)])
def test_incomplete_year_never_reports_an_annual_production_total(year, reported):
    reply = Conversation().ask(f"{year}년 연간 생산량은 몇 대인가요?")
    call, = reply["trace"]
    summary = call["result"]["period_summary"]
    assert not summary["complete"] and summary["total"] is None
    assert summary["reported_months"] == reported and summary["expected_months"] == 12
    assert f"12개월 중 {reported}개월" in reply["answer"] and "확인할 수 없습니다" in reply["answer"]
    if year == 2019:
        assert "h2dcd2019k.pdf" in reply["answer"]


def test_inventory_is_a_month_end_balance_and_not_a_sum():
    reply = Conversation().ask("2025년 연간 재고")
    call, = reply["trace"]
    assert call["result"]["period_summary"]["total"] is None
    assert "2025-12 월말 재고는 583,369대" in reply["answer"]


def test_month_range_uses_the_stated_year_and_year_to_date_boundary():
    reply = Conversation().ask("2024년 7~9월 생산")
    call, = reply["trace"]
    assert (call["args"]["start"], call["args"]["end"]) == ("2024-07", "2024-09")
    reply = Conversation().ask("2024년 7월까지 누적 생산")
    call, = reply["trace"]
    assert (call["args"]["start"], call["args"]["end"]) == ("2024-01", "2024-07")


def test_gap_inside_an_otherwise_available_calendar_year_disables_the_sum(monkeypatch):
    from sense27 import series

    original = series.meti
    def missing_month(measure):
        return {month: value for month, value in original(measure).items() if month != (2025, 6)}
    monkeypatch.setattr(series, "meti", missing_month)
    result = tools.lookup_series("jp_production", "2025-01", "2025-12")
    assert result["period_summary"]["reported_months"] == 11
    assert result["period_summary"]["total"] is None


@pytest.mark.parametrize("query, country", [("말레이시아행", "Malaysia"), ("독일향", "Germany")])
def test_named_export_partner_never_turns_into_japan_or_world(query, country):
    reply = Conversation().ask(f"2023년 {query} ABS 수출")
    call, = reply["trace"]
    assert call["args"]["partner"] == country
    assert query[:-1] in reply["answer"]


@pytest.mark.parametrize("question", [
    "2023년 파라과이행 ABS 수출", "2023년 칠레로 ABS 수출", "2024년 7월 중국 에어컨 생산",
    "2024년 중국의 ABS 수출", "중국 에어컨 생산은?",
])
def test_unknown_destination_or_foreign_reporter_never_substitutes_japan(question):
    reply = Conversation().ask(question)
    assert not reply["trace"]
    assert any(message in reply["answer"] for message in ("없습니다", "제공되지 않습니다"))


def test_yoy_comes_from_the_requested_month_including_when_the_comparator_is_missing():
    for year in (2024, 2021):
        reply = Conversation().ask(f"{year}년 7월 생산 전년비")
        call, = reply["trace"]
        row, = call["result"]["rows"]
        if year == 2024:
            assert f"전년 동월 대비 {row['yoy_pct']:+.1f}%" in reply["answer"]
        else:
            assert row["yoy_pct"] is None and "전년 동월 실적이 없습니다" in reply["answer"]


def test_official_annual_observation_is_available_without_imputing_missing_months():
    reply = Conversation().ask("2024년 한국산 에어컨 수입")
    call, = reply["trace"]
    info = call["result"]["period_summary"]
    assert info["reported_months"] == 11 and info["total"] is None
    assert info["annual_value"] > 0 and "공식 연간 집계" in reply["answer"]
    params = parse_qs(urlsplit(info["annual_source_url"]).query)
    assert params["period"] == ["2024"] and params["partnerCode"] == ["410"]
    assert info["annual_source_url"] in reply["answer"] and "2026" not in reply["answer"]


def test_data_period_is_distinct_from_what_was_published_by_that_date():
    reply = Conversation().ask("2023년 12월까지 당시 공표된 한국의 대일 ABS 수출")
    assert reply["trace"] == [] and "공표" in reply["answer"]


def test_october_shipments_use_jema_and_distinguish_ratio_from_growth():
    reply = Conversation().ask("일본의 2026년 10월 가정용 에어컨 출하는 전년 동월의 몇 %였나요?")
    assert all(text in reply["answer"] for text in ("751,000대", "전년 동월의 158.7%", "+58.7%", "E-JP-013"))
    assert "제조사 판매지수" not in reply["answer"]


@pytest.mark.parametrize("question", [
    "2026-09 일본 에어컨 출하는?", "2026년 10월 일본 4.0kW 이하 에어컨 출하는?",
    "2025년 10월 일본 룸에어컨 출하는?", "중국의 2026년 10월 에어컨 출하는?",
])
def test_shipments_do_not_substitute_a_different_date_scope_or_market(question):
    reply = Conversation().ask(question)
    assert "없습니다" in reply["answer"] and "158.7%" not in reply["answer"]
    assert not reply["trace"]


def test_2019_case_does_not_set_the_2027_payback_rate():
    reply = Conversation().ask("2019년 사례로 2027년 반납률을 정할 수 있나요?")
    assert {call["tool"] for call in reply["trace"]} == {"get_evidence"}
    assert all(text in reply["answer"] for text in ("E-JP-220", "E-JP-101", "2027년 반납률을 정할 수 없습니다", "시나리오 가정"))


@pytest.mark.parametrize("question", ["2023년 생산지수는?", "2023년 일본 에어컨 시장 현황은?"])
def test_year_only_market_or_index_never_uses_the_latest_month(question):
    reply = Conversation().ask(question)
    assert not reply["trace"] and "2023년" in reply["answer"] and "기준월" in reply["answer"]

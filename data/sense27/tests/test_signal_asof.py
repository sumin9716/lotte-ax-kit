"""실적월을 지정한 재생에서 근거와 기준선도 같은 시점에 고정되는지 확인한다."""
import pytest

from sense27 import series, signals


def test_july_replay_cites_input_series_and_distinguishes_release_month():
    replay = signals.observed("2026-07")
    later_cards = {"E-JP-001", "E-JP-003", "E-JP-006", "E-JP-008", "E-JP-009", "E-JP-010", "E-JP-011"}
    assert later_cards.isdisjoint(replay["evidence"])
    assert all(card not in note for card in later_cards for note in replay["notes"])
    sources = replay["series_sources"]
    assert {s["publisher"] for s in sources} == {"일본 경제산업성", "UN Comtrade"}
    assert all(s["through"] == "2026-07" and s["expected_release_month"] == "2026-09" for s in sources)
    assert "period=202607" in next(s["url"] for s in sources if s["publisher"] == "UN Comtrade")
    assert "E-JP-001" in signals.observed()["evidence"]


def test_replay_baseline_and_noise_ignore_later_measurements(monkeypatch):
    cut = (2024, 6)
    before = signals.observed(series.ym(cut))
    original = series.meti

    def revised(measure="production", item=series.ITEM_RAC, as_of=None):
        data = original(measure, item, as_of)
        return {month: value * 3 if month > cut else value for month, value in data.items()}

    monkeypatch.setattr(series, "meti", revised)
    assert signals.observed(series.ym(cut)) == before


def test_replay_reports_when_the_three_month_import_window_is_unavailable():
    with pytest.raises(ValueError, match="2024-03"):
        signals.observed("2024-02")

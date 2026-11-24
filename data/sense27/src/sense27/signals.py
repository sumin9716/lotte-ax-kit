"""관측 신호 요약: 최근 실적이 평년에 비해 어디에 있는가. 통계에서 계산되는 사실만 담는다.

② 판단(judge.py)은 이 결과를 시나리오와 대조한다. 여기에는 시나리오 가정이 들어가지 않는다.
as_of를 주면 그 달까지의 자료만 써서 과거 시점을 재생할 수 있다.
"""
from __future__ import annotations

import statistics as st

from . import baseline, series
from .series import shift, ym

PREBUY_START = (2025, 9)   # 출하가 전년비 증가로 돌아선 첫 달 (근거 E-JP-022)
COVER_YEARS = (2023, 2024, 2025)  # 재고 보유 수준이 달랐던 2021~2022년은 평년에서 뺀다 (근거 E-JP-006)
# 2026-11-24에 받을 수 있었던 최신 월: 생산·수입 9월분, 출하 10월분 → 공표 시차(개월)
PUBLICATION_LAG = {"production": 2, "imports": 2, "shipments": 1}


def _reading(value: float, low: float, high: float, label: str) -> str:
    return f"{label} 아래" if value < low else f"{label} 위" if value > high else label


def _window3(last: tuple[int, int]) -> list[tuple[int, int]]:
    return [shift(last, -2), shift(last, -1), last]


def _level(measure: str, as_of) -> dict:
    data = series.meti(measure, as_of=as_of)
    base = baseline.monthly(measure)
    win = _window3(max(data))
    total, base_total = sum(data[k] for k in win), sum(base[k[1]] for k in win)
    prev = [shift(k, -12) for k in win]
    nz = baseline.noise(measure, 3)
    index = round(total / base_total * 100, 1)
    return {"months": [ym(k) for k in win], "sum": total, "baseline_sum": round(base_total, 1), "index": index,
            "yoy_pct": round(total / sum(data[k] for k in prev) * 100 - 100, 1),
            "last_month_index": round(data[win[-1]] / base[win[-1][1]] * 100, 1),
            "normal_range_index": [round(100 + nz["p10"], 1), round(100 + nz["p90"], 1)],
            "reading": _reading(index, 100 + nz["p10"], 100 + nz["p90"], "평년 범위")}


def _excess(as_of) -> dict:
    prod, sales = series.meti("production", as_of=as_of), series.meti("sales", as_of=as_of)
    bp, bs = baseline.monthly("production"), baseline.monthly("sales")
    last = max(prod)
    if last < PREBUY_START:
        return {"window": None, "note": "급증 시작(2025-09) 이전 시점"}
    win = series.month_range(PREBUY_START, last)
    xp = lambda ks: sum(prod[k] - bp[k[1]] for k in ks)
    xs = lambda ks: sum(sales[k] - bs[k[1]] for k in ks)
    share = lambda ks: round(xp(ks) / xs(ks), 3) if xs(ks) > 0 else None
    recent = win[-3:]
    return {"window": [ym(win[0]), ym(win[-1])],
            "sales_units": round(xs(win)), "production_units": round(xp(win)),
            "domestic_share": share(win), "domestic_share_last2": share(win[-2:]),
            "domestic_share_before_last2": share(win[:-2]) if len(win) > 2 else None,
            "sales_excess_rate_last3": round(st.mean(sales[k] / bs[k[1]] - 1 for k in recent), 3),
            "sales_excess_rate_by_month": {ym(k): round(sales[k] / bs[k[1]] - 1, 3) for k in recent},
            "basis": "기준선(2021~2024 동월 평균) 대비 초과분. 판매는 수입 受入분을 포함한 제조사 판매"}


def _inventory(as_of) -> dict:
    inv, sales = series.meti("inventory", as_of=as_of), series.meti("sales", as_of=as_of)
    last = max(inv)
    cover = lambda k: inv[k] / sales[k]
    past = [round(cover((y, last[1])), 2) for y in COVER_YEARS if (y, last[1]) in inv and (y, last[1]) < last]
    out = {"month": ym(last), "units": inv[last], "cover_months": round(cover(last), 2),
           "yoy_pct": round(inv[last] / inv[shift(last, -12)] * 100 - 100, 1),
           "same_month_2023_2025": past,
           "basis": "월말 재고 ÷ 당월 판매. 제조사 보유분이며 유통·소매 재고는 포함하지 않는다"}
    if past:
        out["reading"] = _reading(out["cover_months"], min(past), max(past), "평소 범위")
    return out


def _imports(as_of) -> dict:
    world, china = series.imports("World", as_of=as_of), series.imports("China", as_of=as_of)
    last = max(world)
    win = _window3(last)
    prev = [shift(k, -12) for k in win]
    out = {"months": [ym(k) for k in win], "sum": sum(world[k] for k in win),
           "china_share_pct": round(sum(china.get(k, 0) for k in win) / sum(world[k] for k in win) * 100, 1)}
    if all(k in world for k in prev):
        out["yoy_pct"] = round(out["sum"] / sum(world[k] for k in prev) * 100 - 100, 1)
        out["last_month_yoy_pct"] = round(world[last] / world[shift(last, -12)] * 100 - 100, 1)
    ytd = [(last[0], m) for m in range(1, last[1] + 1)]
    ytd_prev = [(y - 1, m) for y, m in ytd]
    if all(k in world for k in ytd_prev):
        inc = sum(world[k] for k in ytd) - sum(world[k] for k in ytd_prev)
        inc_cn = sum(china.get(k, 0) for k in ytd) - sum(china.get(k, 0) for k in ytd_prev)
        out["ytd"] = {"months": [ym(ytd[0]), ym(ytd[-1])], "units": sum(world[k] for k in ytd),
                      "yoy_pct": round(sum(world[k] for k in ytd) / sum(world[k] for k in ytd_prev) * 100 - 100, 1),
                      "increase_units": inc, "increase_from_china_units": inc_cn}
    return out


def observed(as_of: str | None = None) -> dict:
    """최근 3개월 기준 관측 신호. as_of("YYYY-MM")를 주면 그 달까지의 자료만 쓴다."""
    cut = series.parse_ym(as_of) if as_of else None
    out = {
        "as_of": {"production": ym(max(series.meti("production", as_of=cut))),
                  "imports": ym(max(series.imports("World", as_of=cut)))},
        "production": _level("production", cut),
        "sales": _level("sales", cut),
        "inventory": _inventory(cut),
        "imports": _imports(cut),
        "excess": _excess(cut),
        "publication_lag_months": PUBLICATION_LAG,
        "evidence": ["E-JP-001", "E-JP-003", "E-JP-006", "E-JP-007", "E-JP-008", "E-JP-009", "E-JP-010", "E-JP-011"],
        "notes": ["한 달치 값은 평년에도 크게 흔들린다. 판단은 3개월 합계로 한다 (E-JP-007).",
                  "시장 지표는 제조사 판매(실내기 4.0kW 이하)로, 공업회 출하보다 범위가 좁다."],
    }
    if cut is None:  # 공업회 최신 출하는 과거 월별이 공개되지 않아 재생할 수 없다
        out["shipments_latest"] = series.shipments_latest()
        out["as_of"]["shipments"] = out["shipments_latest"][0]["period"][:7]
        out["evidence"].append("E-JP-013")
    return out

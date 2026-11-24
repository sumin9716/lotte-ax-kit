"""수집해 둔 공개 통계(data/series/*.csv) 읽기. 조회만 한다. 가정이 들어가는 계산은 여기 두지 않는다.

월 키는 (연, 월) 튜플, 도구로 내보낼 때는 "YYYY-MM" 문자열을 쓴다.
"""
from __future__ import annotations

import csv
from math import fsum, isclose
import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[2]
SERIES_DIR = ROOT / "data" / "series"

ITEM_RAC = "0113"  # METI 품목: 세퍼레이트 실내기 4.0kW 이하 = 가정용 에어컨의 근사
MEASURES = {"production": "生産数量", "sales": "販売数量", "inventory": "月末在庫数量", "receipts": "受入数量"}
METI_FILE = "japan_ac_production_monthly_meti.csv"
IMPORT_FILE = "jp_ac_imports_monthly_by_origin_comtrade.csv"
EXPORT_FILE = "kr_abs_exports_monthly_by_partner_comtrade.csv"
TAX_FILE = "jp_ac_tax_hike_2019_meti.csv"
ANNUAL_EXPORT_FILE = "kr_exports_abs_pc_annual_by_partner.csv"
# 생산·수입은 2026년 11월 수집 당시 9월분, 출하는 10월분까지 공표되었다.
PUBLICATION_LAG = {"production": 2, "imports": 2, "shipments": 1}

# 도구(lookup_series)가 내보내는 시계열: 이름 → (설명, 단위, 출처 근거 카드, 범위 주의)
CATALOG = {
    "jp_production": ("일본 내 에어컨 생산(실내기 4.0kW 이하)", "대", "E-JP-003", "경제산업성 생산동태통계. 가정용의 근사"),
    "jp_sales": ("일본 제조사 판매(실내기 4.0kW 이하, 수입 受入분 포함)", "대", "E-JP-003", "공업회 출하보다 범위가 좁다"),
    "jp_inventory": ("일본 제조사 월말 재고(실내기 4.0kW 이하)", "대", "E-JP-020", "조사 사업소와 계약 창고 보유분. 유통·소매 재고 아님"),
    "jp_receipts": ("일본 제조사 受入(수입·타사 구매·사내 이동·반품)", "대", "E-JP-020", "수입만 따로 떼어 볼 수 없다"),
    "jp_imports": ("일본의 에어컨 수입(HS 841510), 원산지별", "대", "E-JP-010", "partner로 원산지 지정(기본 World)"),
    "kr_abs_exports": ("한국의 ABS(HS 390330) 수출, 상대국별", "kg", "E-JP-017", "국가 합계. 롯데 물량·에어컨용 물량은 구분되지 않는다"),
}


def ym(key: tuple[int, int]) -> str:
    return f"{key[0]}-{key[1]:02d}"


def parse_ym(text: str) -> tuple[int, int]:
    if not isinstance(text, str) or not re.fullmatch(r"[0-9]{4}-(?:0[1-9]|1[0-2])", text):
        raise ValueError(f"월 형식 오류: {text} (YYYY-MM)")
    return int(text[:4]), int(text[5:])


def shift(key: tuple[int, int], n: int) -> tuple[int, int]:
    """key에서 n개월 뒤(음수면 앞)."""
    t = key[0] * 12 + key[1] - 1 + n
    return t // 12, t % 12 + 1


def month_range(start: tuple[int, int], end: tuple[int, int]) -> list[tuple[int, int]]:
    out, k = [], start
    while k <= end:
        out.append(k)
        k = shift(k, 1)
    return out


@lru_cache(maxsize=None)
def _rows(name: str) -> tuple[dict, ...]:
    with (SERIES_DIR / name).open(encoding="utf-8-sig", newline="") as f:
        return tuple(csv.DictReader(f))


def _cut(data: dict, as_of: tuple[int, int] | None) -> dict:
    return data if as_of is None else {k: v for k, v in data.items() if k <= as_of}


def meti(measure: str = "production", item: str = ITEM_RAC, as_of: tuple[int, int] | None = None) -> dict:
    """METI 생산동태통계 월별 값. measure: production | sales | inventory | receipts."""
    name = MEASURES.get(measure, measure)
    out = {}
    for r in _rows(METI_FILE):
        if r["item_code"] == item and r["measure"] == name:
            out[parse_ym(r["period"])] = float(r["value"])
    if not out:
        raise ValueError(f"METI 시계열 없음: measure={measure}, item={item}")
    return _cut(out, as_of)


def imports(partner: str = "World", as_of: tuple[int, int] | None = None) -> dict:
    """일본의 에어컨(HS 841510) 수입 수량(대), 원산지별 월별."""
    out = {}
    for r in _rows(IMPORT_FILE):
        if r["partner"] == partner:
            out[parse_ym(r["month"])] = float(r["qty"] or 0)
    if not out:
        raise ValueError(f"수입 시계열에 없는 원산지: {partner}")
    return _cut(out, as_of)


def imports_annual() -> dict:
    """{연도: {원산지: 수량(대)}}"""
    out: dict = {}
    for r in _rows("jp_ac_imports_annual_by_origin_comtrade.csv"):
        out.setdefault(int(r["year"]), {})[r["partner"]] = float(r["qty"] or 0)
    return out


def kr_abs_exports(partner: str = "Japan", as_of: tuple[int, int] | None = None) -> dict:
    """한국의 ABS(HS 390330) 수출 중량(kg), 상대국별 월별."""
    out: dict = {}
    for r in _rows(EXPORT_FILE):
        if r["partner"] == partner:
            k = parse_ym(r["month"])
            out[k] = out.get(k, 0.0) + float(r["net_weight_kg"] or 0)
    if not out:
        raise ValueError(f"수출 시계열에 없는 상대국: {partner}")
    return _cut(out, as_of)


def shipments_fy() -> list[dict]:
    """일본냉동공조공업회 회계연도별 가정용 에어컨 국내 출하."""
    return [{"fiscal_year": int(r["fiscal_year"]), "units": int(r["units"]), "status": r["status"]}
            for r in _rows("japan_rac_shipments_fy_jraia.csv")]


def shipments_latest() -> list[dict]:
    """일본전기공업회 최신 월·누계(천 대, 전년비 %). 월별 과거 시계열은 공개되지 않는다."""
    return [{"period": r["period"], "units_thousand": float(r["units_thousand"]), "yoy_ratio_pct": float(r["yoy_pct"])}
            for r in _rows("japan_rac_shipments_latest_jema.csv")]


def period_source(name: str, through: tuple[int, int], partner: str | None = None) -> dict:
    """반환한 마지막 실적월의 데이터셋. 공표 예상월은 해당 통계의 시차를 아는 경우에만 계산한다."""
    unit = CATALOG[name][1]
    if name in ("jp_imports", "kr_abs_exports"):
        if name == "jp_imports":
            dataset, file = "일본 신고 에어컨 수입 HS 841510", IMPORT_FILE
            reporter, hs, flow, lag = 392, "841510", "M", PUBLICATION_LAG["imports"]
        else:
            dataset, file = "한국 신고 ABS 수출 HS 390330", EXPORT_FILE
            reporter, hs, flow, lag = 410, "390330", "X", None
        publisher = "UN Comtrade"
        query = {"reporterCode": reporter, "cmdCode": hs, "flowCode": flow,
                 "period": f"{through[0]:04d}{through[1]:02d}"}
        if partner is not None:
            query["partnerCode"] = next(row["partner_code"] for row in _rows(file) if row["partner"] == partner)
        url = "https://comtradeapi.un.org/public/v1/preview/C/M/HS?" + urlencode(query)
    else:
        dataset, file = "생산동태통계 실내기 4.0kW 이하", METI_FILE
        publisher, lag = "일본 경제산업성", PUBLICATION_LAG["production"]
        url = "https://www.meti.go.jp/statistics/tyo/seidou/result/ichiran/08_seidou.html"
    return {"publisher": publisher, "dataset": dataset, "unit": unit, "file": "data/series/" + file,
            "url": url, "through": ym(through), "expected_release_month": ym(shift(through, lag)) if lag is not None else None}


def _period_summary(name, lo, hi, data, rows):
    expected = (hi[0] - lo[0]) * 12 + hi[1] - lo[1] + 1
    if expected < 1:
        raise ValueError("시작월이 종료월보다 늦습니다.")
    complete = len(rows) == expected
    total = fsum(row["value"] for row in rows) if complete and name != "jp_inventory" else None
    summary = {"start": ym(lo), "end": ym(hi), "complete": complete, "expected_months": expected,
               "reported_months": len(rows), "total": total}
    if total is not None:
        previous = [data.get(shift(parse_ym(row["month"]), -12)) for row in rows]
        if all(value is not None for value in previous) and (prior_total := fsum(previous)):
            summary["yoy_pct"] = round((total / prior_total - 1) * 100, 1)
    if name == "kr_abs_exports":
        for row in rows:
            row["tonnes"] = row["value"] / 1000
        summary["total_tonnes"] = total / 1000 if total is not None else None
    return summary


def _annual_trade(name, lo, hi, partner):
    if lo[0] != hi[0] or (lo[1], hi[1]) != (1, 12) or name not in ("jp_imports", "kr_abs_exports"):
        return None
    if name == "kr_abs_exports":
        file, measure, unit = ANNUAL_EXPORT_FILE, "net_weight_kg", "kg"
        reporter, hs, flow, label = 410, "390330", "X", "한국 신고 ABS 연간 수출"
    else:
        file, measure, unit = "jp_ac_imports_annual_by_origin_comtrade.csv", "qty", "대"
        reporter, hs, flow, label = 392, "841510", "M", "일본 신고 에어컨 연간 수입"
    row = next((r for r in _rows(file) if r["year"] == str(lo[0]) and r["partner"] == partner
                and r.get("product", "ABS") == "ABS" and r[measure]), None)
    if not row:
        return None
    params = {"reporterCode": reporter, "cmdCode": hs, "flowCode": flow,
              "period": lo[0], "partnerCode": row["partner_code"]}
    url = "https://comtradeapi.un.org/public/v1/preview/C/A/HS?" + urlencode(params)
    source = {"publisher": "UN Comtrade", "dataset": f"{label} HS {hs}", "unit": unit,
              "file": "data/series/" + file, "url": url, "through": ym(hi), "expected_release_month": None}
    return float(row[measure]), source


def lookup(series: str, start: str | None = None, end: str | None = None, partner: str | None = None) -> dict:
    """도구용 조회. 값과 전년 동월 대비를 함께 준다."""
    if series not in CATALOG:
        raise ValueError(f"알 수 없는 시계열 '{series}'. 사용 가능: {', '.join(CATALOG)}")
    label, unit, source, caution = CATALOG[series]
    if series == "jp_imports":
        data = imports(partner or "World")
    elif series == "kr_abs_exports":
        data = kr_abs_exports(partner or "Japan")
    else:
        data = meti(series[3:])
    lo = parse_ym(start) if start is not None else min(data)
    hi = parse_ym(end) if end is not None else max(data)
    historical = {}
    if start and end and lo < min(data) and series in ("jp_production", "jp_sales"):
        column = "production" if series == "jp_production" else "manufacturer_sales"
        historical = {parse_ym(row["month"]): row for row in _rows(TAX_FILE)
                      if lo <= parse_ym(row["month"]) <= hi}
        data = {**{k: float(row[column]) for k, row in historical.items()}, **data}
    available = sorted(k for k in data if k <= hi)
    rows = []
    for k in available:
        if lo <= k:
            prev = data.get(shift(k, -12))
            rows.append({"month": ym(k), "value": data[k],
                         "yoy_pct": round(data[k] / prev * 100 - 100, 1) if prev else None})
    result = {"series": series, "label": label, "unit": unit, "partner": partner, "rows": rows,
              "first_month": ym(available[0]) if available else None, "last_month": ym(available[-1]) if available else None,
              "source": source, "caution": caution}
    if end is not None:
        result.update(source=None, series_sources=[])
        selected_partner = partner
        if series in ("jp_imports", "kr_abs_exports") and not selected_partner:
            selected_partner = "World" if series == "jp_imports" else "Japan"
        if start is not None:
            summary = result["period_summary"] = _period_summary(series, lo, hi, data, rows)
            if annual := _annual_trade(series, lo, hi, selected_partner):
                value, annual_source = annual
                summary.update(annual_value=value, annual_source_url=annual_source["url"])
                if summary["total"] is not None:
                    summary["annual_matches_months"] = isclose(value, summary["total"], rel_tol=0, abs_tol=0.01)
                if unit == "kg":
                    summary["annual_tonnes"] = value / 1000
                result["series_sources"].append(annual_source)
        if rows:
            if historical:
                last_historical = max(historical)
                result["series_sources"].append({"publisher": "일본 경제산업성", "dataset": "생산동태통계 2019년 연보 표 (13)",
                    "unit": unit, "file": "data/series/" + TAX_FILE, "url": historical[last_historical]["source_url"],
                    "through": ym(last_historical), "expected_release_month": None})
            if available[-1] not in historical:
                result["series_sources"].append(period_source(series, available[-1], selected_partner))
    return result

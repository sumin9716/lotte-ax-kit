"""저장된 METI 생산 통계로 선구매 기간에 전망을 재생한다.

python evals/backtest_prebuy.py
python evals/backtest_prebuy.py --json
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from sense27 import baseline, forecast, scenarios, series, signals

THROUGH = "2026-09"  # 이 검증의 동결 시점. 2027년 반동 구간은 검증 밖이다.
MODELS = {"same_month_mean": "평년 동월 평균", "previous_year": "전년 동월 실적", "conditioned": "관측 조건부 전망"}
LIMITATIONS = [
    "목표월이 여러 원점에서 반복된다. 집계의 각 행을 독립적인 성능 관측으로 세기 어렵다.",
    "한 차례 선구매 국면의 사후 재생이며 폭염·보조금 등 외부 요인의 효과를 분리하지 않았다.",
    "가정과 방법을 정한 뒤 현재 저장본으로 과거를 재생했다. 발표 당시의 통계 개정 이력은 없다.",
    "2027년 반동과 실제 ABS 발주·회사 판매의 전향적 예측 성능은 아직 검증되지 않았다.",
]


def replay(document, cutoff, lag):
    """모든 후보가 같은 목표월과 같은 실적을 공유하는 원점별 행을 만든다."""
    prebuy_start = series.parse_ym(document["window"]["prebuy_start"])
    prebuy_end = series.parse_ym(document["window"]["prebuy_end"])
    years = tuple(document["baseline"]["years"])
    normal = baseline.monthly("production", years)
    production = series.meti("production")
    common = production.keys() & series.meti("sales").keys()
    ids = [s["id"] for s in document["scenarios"]]
    final = min(prebuy_end, cutoff)
    rows = []
    for origin in sorted(m for m in common if prebuy_start <= m < final and (max(years), 12) <= m):
        origin_text = series.ym(origin)
        observed = signals.observed(as_of=origin_text)
        if observed["as_of"]["production"] != origin_text:
            raise ValueError(f"{origin_text}에서 생산 관측월이 다릅니다.")
        excess = observed["excess"]
        hints = {"remaining_excess_rate": excess.get("sales_excess_rate_last3"),
                 "domestic_share_up": excess.get("domestic_share")}
        if any(value is None for value in hints.values()):
            continue
        changes = []
        for param, value in hints.items():
            low, high = document["parameters"][param]["range"]
            changes.append({"param": param, "op": "set", "value": min(high, max(low, value))})
        paths = [forecast.path(scenario_id, changes=changes, as_of=origin_text) for scenario_id in ids]
        order = series.ym(series.shift(origin, lag))
        for h in range(1, lag + 4):
            target = series.shift(origin, h)
            previous = series.shift(target, -12)
            if target > final or target not in common or previous not in production or previous > origin:
                continue
            target_text = series.ym(target)
            predicted = [p["production"][p["months"].index(target_text)] for p in paths]
            if not all(math.isclose(v, predicted[0], rel_tol=0, abs_tol=1e-8) for v in predicted):
                raise ValueError(f"{origin_text} 원점, {target_text} 목표월의 선구매 경로가 시나리오별로 다릅니다.")
            rows.append({
                "origin": origin_text, "estimated_publication_order_month": order, "target": target_text,
                "h_from_origin": h, "h_from_order": h - lag, "rate_window_months": len(excess["sales_excess_rate_by_month"]),
                "raw_signals": hints, "applied_parameters": {c["param"]: c["value"] for c in changes},
                "actual": production[target], "same_month_mean": normal[target[1]], "previous_year": production[previous],
                "conditioned": predicted[0],
            })
    return rows


def summary(label, rows):
    origins = sorted({r["origin"] for r in rows})
    targets = sorted({r["target"] for r in rows})
    orders = sorted({r["estimated_publication_order_month"] for r in rows})
    metrics = {}
    if rows:
        total = sum(r["actual"] for r in rows)
        for model in MODELS:
            errors = [abs(r[model] - r["actual"]) for r in rows]
            metrics[model] = {"WAPE_pct": 100 * sum(errors) / total if total else None, "MAE_units": statistics.mean(errors)}
    return {
        "label": label, "n": len(rows), "unique_origins": len(origins), "unique_targets": len(targets),
        "origin_range": [origins[0], origins[-1]] if rows else [],
        "estimated_publication_order_range": [orders[0], orders[-1]] if rows else [],
        "target_range": [targets[0], targets[-1]] if rows else [], "metrics": metrics,
    }


def complete_origins(rows, field):
    horizons = {}
    for row in rows:
        horizons.setdefault(row["origin"], set()).add(row[field])
    return [row for row in rows if {1, 2, 3} <= horizons[row["origin"]]]


def evaluate():
    document = scenarios.load()
    lag = signals.PUBLICATION_LAG["production"]
    rows = replay(document, series.parse_ym(THROUGH), lag)
    if not rows:
        raise ValueError("관측 신호 두 개와 목표월 생산 실적이 모두 있는 원점이 없습니다.")
    near = [r for r in rows if 1 <= r["h_from_origin"] <= 3]
    future = [r for r in rows if 1 <= r["h_from_order"] <= 3]
    groups = {}
    for h in range(1, lag + 4):
        horizon = [r for r in rows if r["h_from_origin"] == h]
        groups[f"origin+{h}"] = summary(f"실적월 +{h}", horizon)
        groups[f"full_rate_window_origin+{h}"] = summary(f"초과율 관측 3개월 충족, 실적월 +{h}",
                                                        [r for r in horizon if r["rate_window_months"] == 3])
    groups["origin+1..3"] = summary("실적월 +1~3, 관측 가능한 행", near)
    groups["balanced_origin+1..3"] = summary("실적월 +1~3, 세 실적이 모두 있는 원점", complete_origins(near, "h_from_origin"))
    groups["order+1..3"] = summary("발주월 +1~3, 관측 가능한 행", future)
    groups["balanced_order+1..3"] = summary("발주월 +1~3, 세 실적이 모두 있는 원점", complete_origins(future, "h_from_order"))
    return {
        "series": series.CATALOG["jp_production"][0], "source_file": "data/series/japan_ac_production_monthly_meti.csv",
        "unit": "대", "evaluation_through": THROUGH, "baseline_years": document["baseline"]["years"],
        "publication_lag_months": lag, "models": MODELS,
        "definitions": {"WAPE_pct": "100 × 절대오차 합 / 실적 합", "MAE_units": "절대오차 평균(대)",
                        "origin": "공개 통계 실적의 귀속월", "estimated_publication_order_month": "귀속월에서 공표 시차만큼 뒤인 예상 발주월"},
        "groups": groups, "limitations": LIMITATIONS, "rows": rows,
    }


def display(report):
    lag = report["publication_lag_months"]
    groups = report["groups"]
    years = report["baseline_years"]
    print(f"{report['series']} · {years[0]}~{years[-1]}년 평년 기준 · {report['evaluation_through']} 실적까지")
    print(f"공표와 발주 시점은 실적월에서 {lag}개월 뒤로 두었습니다. 실적월 +{lag + 1}이 발주 다음 달입니다.")
    print("표의 각 모델 열은 물량 가중 오차율(WAPE, %) / 평균 절대오차(MAE, 대)입니다. 낮을수록 정확합니다.\n")
    print("| 평가 기간 | 원점 범위 | 목표월 범위 | 건수 / 서로 다른 목표월 | " + " | ".join(MODELS.values()) + " |")
    print("|---|---|---|---:|---:|---:|---:|")
    keys = [f"origin+{h}" for h in range(1, lag + 4)] + [
        "origin+1..3", "balanced_origin+1..3", "order+1..3", "balanced_order+1..3"]
    for key in keys:
        group = groups[key]
        if not group["n"]:
            continue
        metrics = []
        for k in MODELS:
            model = group["metrics"][k]
            wape = "미정" if model["WAPE_pct"] is None else f"{model['WAPE_pct']:.2f}%"
            metrics.append(f"{wape} / {model['MAE_units']:,.0f}")
        print(f"| {group['label']} | {'~'.join(group['origin_range'])} | {'~'.join(group['target_range'])} | "
              f"{group['n']} / {group['unique_targets']} | " + " | ".join(metrics) + " |")
    print("\n실적월 +1~3의 표본 구성에 따른 차이")
    for key in ("origin+1..3", "balanced_origin+1..3"):
        g = groups[key]
        if g["metrics"]:
            print(f"- {g['label']} · 평년 {g['metrics']['same_month_mean']['WAPE_pct']:.3f}% / "
                  f"조건부 {g['metrics']['conditioned']['WAPE_pct']:.3f}%")
    print("\n" + "\n".join("- " + note for note in report["limitations"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="검증 범위, 모든 집계 및 원점·목표월별 상세를 JSON으로 출력")
    args = parser.parse_args()
    report = evaluate()
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    else:
        display(report)


if __name__ == "__main__":
    main()

"""Fit one three-way blend of as-issued monthly production forecasts, then forecast 2027."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
from scipy.optimize import linprog

from benchmark_attention import PROJECT, csv_report, load_panel, select_device, series
from tune_attention import project, summarize
from sense27 import baseline, scenarios

# Use the raw boosting output. The earlier tree_selected already includes a seasonal component.
COMPONENTS = ("tree_original", "seasonal_mean", "lstm_compact")
NAMES = ("tree", "seasonal", "lstm")
MODEL_COLUMNS = ("tree_original", "lstm_compact")


def dated_fit(rows, cutoff):
    """Minimize pooled out-of-origin WAPE on mature targets, preserving all three models."""
    known = [r for r in rows if r["target_month"] <= cutoff and r["actual"] is not None]
    if not known or len({r["target_month"] for r in known}) != len(known):
        raise ValueError("Expected unique observed target months through the calibration cutoff")
    if any(r["issue_month"] >= r["target_month"] for r in known):
        raise ValueError("Component predictions must have been issued before their target")
    actual = np.asarray([r["actual"] for r in known])
    forecasts = np.asarray([[r[key] for key in COMPONENTS] for r in known])
    if not np.isfinite(forecasts).all() or not np.isfinite(actual).all() or np.any(actual <= 0):
        raise ValueError("Invalid calibration values")
    # The denominator of WAPE is constant. Minimize one absolute-error slack per month.
    scale = actual.mean()
    observations = len(known)
    unit_slack = -np.eye(observations)
    constraints = np.vstack((np.column_stack((forecasts / scale, unit_slack)),
                             np.column_stack((-forecasts / scale, unit_slack))))
    limits = np.concatenate((actual, -actual)) / scale
    objective = np.r_[np.zeros(3), np.ones(observations)]
    weight_sum = np.r_[np.ones(3), np.zeros(observations)][None, :]

    def best(min_share):
        result = linprog(objective, A_ub=constraints, b_ub=limits, A_eq=weight_sum, b_eq=[1.0],
                         bounds=[(min_share, 1.0)] * 3 + [(0., None)] * observations, method="highs")
        if not result.success:
            raise RuntimeError(f"Ensemble weight optimization failed: {result.message}")
        weights = result.x[:3]
        loss = 100 * np.abs(forecasts @ weights - actual).sum() / actual.sum()
        return {"weights_pct": dict(zip(NAMES, (weights * 100).tolist())), "fit_wape_pct": float(loss)}

    return {"cutoff": cutoff, "n_calibration_months": len(known),
            "first_target": min(r["target_month"] for r in known),
            "last_target": max(r["target_month"] for r in known),
            "three_way": best(0.01), "allow_zero": best(0.)}


def blend(row, weights):
    return sum(row[c] * weights[k] for k, c in zip(NAMES, COMPONENTS)) / 100


def apply_fit(rows, fit):
    weights = fit["three_way"]["weights_pct"]
    for row in rows:
        row["ensemble"] = blend(row, weights)
        row.update({k + "_weight_pct": value for k, value in weights.items()})


def save_snapshot(path, snapshot):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as fp:
        fp.write(json.dumps(snapshot, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
        temp = Path(fp.name)
    temp.chmod(0o644)
    temp.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", choices=("cpu", "auto", "mps"), default="auto")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--publish", action="store_true", help="Update the app's frozen 2027 forecast snapshot")
    args = parser.parse_args()
    device = select_device(args.device)
    months, production, features = load_panel()
    observations, test_rows, fits = [], [], []
    for year in range(2022, 2027):
        origin = (year, 9)
        test_or_forecast = year >= 2024
        if test_or_forecast:
            fit = dated_fit(observations, series.ym(origin))
            fits.append(fit)
        # Base model inputs are censored at the origin; actuals are attached only as they mature.
        end = months.index(origin) + 1
        panel = (months[:end], production[:end], features[:end])
        target_end = (year + 1, 12) if year == 2026 else min((year + 1, 12), months[-1])
        rows = project(panel, year, MODEL_COLUMNS, device, target_end)
        if test_or_forecast:
            apply_fit(rows, fit)
        if year < 2026:
            for row in rows:
                idx = months.index(series.parse_ym(row["target_month"]))
                row["actual"] = float(production[idx])
            observations.extend(rows)
            if test_or_forecast:
                test_rows.extend(rows)
        else:
            future = rows
    if len(test_rows) != 21 or len(future) != 12:
        raise ValueError("Incomplete rolling evaluation or 2027 forecast")
    for row in future:
        row["production_units"] = round(row["ensemble"])
    scored_models = ("ensemble", *COMPONENTS)
    scores = {"rolling": summarize(test_rows, scored_models)}
    for year in ("2025", "2026"):
        scores[year] = summarize([r for r in test_rows if r["target_month"].startswith(year)], scored_models)
    final = fits[-1]
    baseline_years = tuple(scenarios.load()["baseline"]["years"])
    monthly_baseline = baseline.monthly("production", baseline_years)
    q1_indices = [row["production_units"] / monthly_baseline[month] * 100
                  for month, row in enumerate(future[:3], start=1)]
    snapshot = {
        "observation_through": final["cutoff"], "issue_month": future[0]["issue_month"],
        "target": "Japan METI item 0113, split indoor units up to 4.0 kW", "unit": "units",
        "weights_pct": final["three_way"]["weights_pct"],
        "annual_units": sum(r["production_units"] for r in future),
        "evaluation_months": len(test_rows), "test_wape_pct": scores["rolling"]["ensemble"]["wape_pct"],
        "seasonal_test_wape_pct": scores["rolling"]["seasonal_mean"]["wape_pct"],
        "months": [{"month": r["target_month"], "production_units": r["production_units"]} for r in future],
        "test_months_under": scores["rolling"]["ensemble"]["months_under"],
        "test_bias_pct": round(scores["rolling"]["ensemble"]["bias_pct"], 2),
        "test_bias_formula": "100 × Σ(예측 − 실적) ÷ Σ실적",
        "q1_mean_index": round(float(np.mean(q1_indices)), 2),
        "q1_baseline_years": list(baseline_years),
        "q1_mean_index_formula": "1~3월 각각의 월별 전망 대수(production_units) ÷ 기준 연도 동월 평균 생산 대수 × 100을 산술평균",
        "evaluation_vintage": "현재 저장본으로 재생",
    }
    report = {"selection": "Minimum pooled unit-volume WAPE via continuous linear programming. Each model at least 1%.",
              "as_issued_fits": fits, "scores": scores,
              "device": device, "components": dict(zip(NAMES, COMPONENTS)),
              "limits": ["Historical September cutoffs use the currently stored statistical vintage.",
                         "21 scored targets span two origins already examined in earlier model development.",
                         "2027 has no observed outcomes. No explicit policy or demand-rebound input."],
              "forecast_2027": snapshot}
    dest = args.output_dir
    dest.mkdir(parents=True, exist_ok=True)
    csv_report(dest / "forecast_2027.csv", future)
    csv_report(dest / "rolling_backtest.csv", test_rows)
    csv_report(dest / "component_hindcasts.csv", observations)
    save_snapshot(dest / "ensemble_report.json", report)
    save_snapshot(dest / "production_ensemble_2027.json", snapshot)
    if args.publish:
        save_snapshot(PROJECT / "data/models/production_ensemble_2027.json", snapshot)
    print(json.dumps({"weights": snapshot["weights_pct"], "annual_units": snapshot["annual_units"],
                      "rolling_wape_pct": snapshot["test_wape_pct"], "fits": fits}, indent=2))


if __name__ == "__main__":
    main()

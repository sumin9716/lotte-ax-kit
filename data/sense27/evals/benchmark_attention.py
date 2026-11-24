"""Compare direct monthly production forecasts at the actual November decision horizon."""
from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
import sys

import numpy as np
import torch

from challenger_lstm import fit_predict as fit_lstm
from challenger_tree import fit_predict as fit_tree

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "src"))
from sense27 import forecast, scenarios, series, signals

LOOKBACK = 12
HORIZONS = range(4, 16)
SEEDS = (27, 73, 101)
SEPTEMBERS = (2022, 2023, 2024, 2025, 2026)
MEASURES = ("production", "sales", "inventory", "receipts")
STUDY_MODELS = ("attention_lstm", "boosted_tree", "seasonal_mean", "seasonal_naive")


def load_panel():
    """One row per month, keeping the same METI item, unit and measures across files."""
    values = {}
    for file in ("jp_ac_production_historical_meti.csv", series.METI_FILE):
        with (series.SERIES_DIR / file).open(encoding="utf-8-sig", newline="") as fp:
            for row in csv.DictReader(fp):
                if row["item_code"] != series.ITEM_RAC or row["unit"] != "台":
                    continue
                if row["measure"] not in (series.MEASURES[m] for m in MEASURES):
                    continue
                month = series.parse_ym(row["period"])
                if month > (2026, 9):
                    continue
                cell = (month, row["measure"])
                if cell in values:
                    raise ValueError(f"Duplicate observation: {cell}")
                values[cell] = float(row["value"])
    months = series.month_range((2018, 1), (2026, 9))
    panel = np.array([[values[m, series.MEASURES[k]] for k in MEASURES] for m in months])
    if not np.isfinite(panel).all() or (panel <= 0).any():
        raise ValueError("Expected positive observations for the selected item and unit")
    angle = np.array([2 * math.pi * (m[1] - 1) / 12 for m in months])
    features = np.column_stack([np.log(panel), np.sin(angle), np.cos(angle)])
    return months, panel[:, 0], features


def seasonal_reference(production, origin, horizon):
    # For h=13..15 even target-12 is unknown at the origin.
    latest = origin - ((-horizon) % 12)
    idx = list(range(latest, max(-1, latest - 48), -12))
    prior = production[idx]
    return float(prior.mean()), float(prior[0])


def examples(production, features, cutoff, horizon, reference=seasonal_reference):
    windows, targets = [], []
    for end in range(LOOKBACK - 1, cutoff - horizon + 1):
        anchor, _ = reference(production, end, horizon)
        windows.append(features[end - LOOKBACK + 1:end + 1])
        targets.append(math.log(production[end + horizon] / anchor))
    return np.asarray(windows), np.asarray(targets)


def forecast_from_origin(months, production, features, year, device):
    origin = (year, 9)
    cutoff = months.index(origin)
    window = features[None, cutoff - LOOKBACK + 1:cutoff + 1, :]
    rows, diagnostics = [], []
    for h in HORIZONS:
        target = series.shift(origin, h)
        # Retrospective rows without a target cannot be scored.
        if year < SEPTEMBERS[-1] and target > months[-1]:
            continue
        train_x, train_y = examples(production, features, cutoff, h)
        anchor, previous = seasonal_reference(production, cutoff, h)
        tree_pred = fit_tree(train_x, train_y, window)[0]
        seed_predictions = {}
        for seed in SEEDS:
            prediction, stats = fit_lstm(train_x, train_y, window, seed=seed,
                                          device=device, validation_gap=h - 1)
            seed_predictions[f"lstm_seed_{seed}"] = float(anchor * np.exp(prediction[0]))
            diagnostics.append(dict(stats, observation_origin=series.ym(origin), horizon=h, seed=seed))
        row = {
            "observation_origin": series.ym(origin),
            "issue_month": series.ym(series.shift(origin, series.PUBLICATION_LAG["production"])),
            "target_month": series.ym(target), "horizon_from_observation": h,
            "phase": "forecast" if year == SEPTEMBERS[-1] else ("development" if year <= 2023 else "holdout"),
            "actual": float(production[cutoff + h]) if target <= months[-1] else None,
            "attention_lstm": float(np.mean(list(seed_predictions.values()))),
            "boosted_tree": float(anchor * np.exp(tree_pred)),
            "seasonal_mean": anchor, "seasonal_naive": previous, **seed_predictions,
        }
        rows.append(row)
    return rows, diagnostics


def policy_forecasts(rows):
    # Before 2025-09 the existing SENSE-27 prebuy replay has no observed prebuy signal.
    historical_origin = "2025-09"
    signal = signals.observed(as_of=historical_origin)["excess"]
    doc = scenarios.load()
    overrides = []
    for param, key in (("remaining_excess_rate", "sales_excess_rate_last3"), ("domestic_share_up", "domestic_share")):
        lo, hi = doc["parameters"][param]["range"]
        overrides.append({"param": param, "op": "set", "value": min(hi, max(lo, signal[key]))})
    replay = forecast.path("A_demand_holds", changes=overrides, as_of=historical_origin)
    replay_values = dict(zip(replay["months"], replay["production"]))
    for row in rows:
        if row["observation_origin"] == historical_origin:
            row["existing_prebuy_replay"] = replay_values[row["target_month"]]
    for scenario in doc["scenarios"]:
        path = forecast.run(scenario["id"], as_of="2026-09")
        values = dict(zip(path["months"], path["production"]))
        for row in rows:
            if row["phase"] == "forecast":
                row[scenario["id"]] = values[row["target_month"]]


def metrics(rows, models):
    scores = {}
    for model in models:
        samples = [r for r in rows if r.get(model) is not None and r["actual"] is not None]
        if samples:
            actual = np.array([r["actual"] for r in samples])
            error = np.array([r[model] for r in samples]) - actual
            scores[model] = {
                "months": len(samples), "wape_pct": float(100 * np.abs(error).sum() / actual.sum()),
                "mae_units": float(np.abs(error).mean()),
                "bias_pct": float(100 * error.sum() / actual.sum()),
            }
    return scores


def csv_report(path, rows):
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", encoding="utf-8-sig", newline="") as fp:
        writer = csv.DictWriter(fp, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def select_device(requested):
    if requested == "cpu":
        return "cpu"
    if torch.backends.mps.is_available():
        return "mps"
    if requested == "mps":
        raise RuntimeError("MPS is unavailable to this Python process. Use --device auto or cpu.")
    return "cpu"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", choices=("cpu", "mps", "auto"), default="auto")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    device = select_device(args.device)
    torch.set_num_threads(1)
    months, production, features = load_panel()
    rows, diagnostics = [], []
    for year in SEPTEMBERS:
        predictions, stats = forecast_from_origin(months, production, features, year, device)
        rows.extend(predictions)
        diagnostics.extend(stats)
        print(f"{year}-09: {len(predictions)} target months, device={device}", flush=True)
    policy_forecasts(rows)
    seeds = [f"lstm_seed_{seed}" for seed in SEEDS]
    history = [r for r in rows if r["phase"] != "forecast"]
    future = [r for r in rows if r["phase"] == "forecast"]
    scores = {phase: metrics([r for r in history if r["phase"] == phase], (*STUDY_MODELS, *seeds))
              for phase in ("development", "holdout")}
    for year in SEPTEMBERS[:-1]:
        subset = [r for r in history if r["observation_origin"] == f"{year}-09"]
        scores[f"target_{year+1}"] = metrics(subset, (*STUDY_MODELS, "existing_prebuy_replay", *seeds))
    report = {
        "target": "METI item 0113 (indoor split air conditioner <=4.0kW), production in units",
        "observations": len(months), "first_month": series.ym(months[0]), "last_month": series.ym(months[-1]),
        "torch_version": str(torch.__version__), "numpy_version": np.__version__,
        "device": device, "mps_built": torch.backends.mps.is_built(), "mps_available": torch.backends.mps.is_available(),
        "seeds": SEEDS, "test_rule": "Frozen annual September origins, nonoverlapping next-year targets; latest year partial",
        "features": [*MEASURES, "calendar_sin", "calendar_cos"], "lookback_months": LOOKBACK,
        "target_transform": "log(target / mean of last up to four known like-months at the feature origin)",
        "limits": ["Current statistical vintage truncated at each origin", "No observed 2027 policy/rebound outcomes",
                   "Only 21 final evaluation months in two distinct origins; 2026 has January through September only",
                   "Historical policy replay is retrospective and only defined after 2025-09"],
        "scores": scores, "total_forecast_2027_units": {m: sum(r[m] for r in future)
            for m in (*STUDY_MODELS, *(s["id"] for s in scenarios.load()["scenarios"]))},
        "training": diagnostics,
    }
    if not all(np.isfinite(r[m]) and r[m] > 0 for r in rows for m in STUDY_MODELS):
        raise ValueError("Invalid production forecast")
    dest = args.output_dir
    dest.mkdir(parents=True, exist_ok=True)
    csv_report(dest / "hindcasts.csv", history)
    csv_report(dest / "forecast_2027.csv", future)
    (dest / "benchmark.json").write_text(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False)+"\n", encoding="utf-8")
    for model, score in scores["holdout"].items():
        print(f"holdout {model}: WAPE {score['wape_pct']:.2f}%")


if __name__ == "__main__":
    main()

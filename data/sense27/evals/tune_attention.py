"""Select model and seasonal correction weights using only targets known by September 2024."""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path

import numpy as np
import torch

from benchmark_attention import (HORIZONS, LOOKBACK, SEEDS, csv_report, examples, load_panel,
                                 metrics, policy_forecasts, seasonal_reference, select_device, series)
from challenger_lstm import LSTMSettings, fit_predict as fit_lstm
from challenger_tree import TreeSettings, fit_predict as fit_tree


@dataclass(frozen=True)
class Candidate:
    settings: object
    adjust_level: bool = False


CANDIDATES = {
    "lstm_original": Candidate(LSTMSettings()),
    "lstm_compact": Candidate(LSTMSettings(hidden=4, lr=.004, decay=.05, dropout=.15)),
    "lstm_recent": Candidate(LSTMSettings(hidden=4, lr=.004, decay=.05, dropout=.15, half_life=18)),
    "lstm_recent_level": Candidate(LSTMSettings(hidden=4, lr=.004, decay=.05, dropout=.15, half_life=18), True),
    "tree_original": Candidate(TreeSettings()),
    "tree_recent": Candidate(TreeSettings(rounds=24, lr=.035, min_leaf=8, half_life=18)),
}
MIX = (0.0, 0.5, 1.0)
CUTOFF = (2024, 9)
SECONDARY_ORIGINS = (2024, 2025)


def recent_reference(production, origin, horizon):
    """Half-adjust the seasonal level on a log scale with the past six observed months."""
    mean, last = seasonal_reference(production, origin, horizon)
    observed, expected = 0., 0.
    for i in range(max(12, origin - 5), origin + 1):
        normal, _ = seasonal_reference(production, i - 1, 1)
        expected += normal
        observed += production[i]
    return (mean * np.sqrt(observed / expected) if expected else mean), last


def project(panel, year, names, device, last_target):
    months, actual, features = panel
    origin = (year, 9)
    index = months.index(origin)
    # Training and reference functions receive physically truncated arrays.
    history, x = actual[:index + 1], features[:index + 1]
    rows = []
    for h in HORIZONS:
        target = series.shift(origin, h)
        if target > last_target:
            continue
        seasonal, naive = seasonal_reference(history, index, h)
        row = {"observation_origin": series.ym(origin), "issue_month": series.ym(series.shift(origin, 2)),
               "target_month": series.ym(target), "horizon_from_observation": h,
               "actual": float(actual[index + h]) if index + h < len(actual) else None,
               "seasonal_mean": seasonal, "seasonal_naive": naive}
        window = x[None, -LOOKBACK:, :]
        inputs = {}
        for name in names:
            candidate = CANDIDATES[name]
            reference = recent_reference if candidate.adjust_level else seasonal_reference
            if reference not in inputs:
                inputs[reference] = (*examples(history, x, index, h, reference), reference(history, index, h)[0])
            train_x, train_y, anchor = inputs[reference]
            if isinstance(candidate.settings, TreeSettings):
                prediction = fit_tree(train_x, train_y, window, config=candidate.settings)
                row[name] = float(anchor * np.exp(prediction[0]))
            else:
                forecasts = []
                for seed in SEEDS:
                    pred, _ = fit_lstm(train_x, train_y, window, seed=seed, device=device,
                                       validation_gap=h - 1, config=candidate.settings)
                    forecasts.append(float(anchor * np.exp(pred[0])))
                row[name] = float(np.mean(forecasts))
        rows.append(row)
    return rows


def blend(row, name, weight):
    return row["seasonal_mean"] + weight * (row[name] - row["seasonal_mean"])


def choose(dev, family):
    if not dev or any(r["target_month"] > series.ym(CUTOFF) for r in dev):
        raise ValueError("Selection contains targets not known by the first secondary origin")
    groups = [[r for r in dev if r["target_month"][:4] == year] for year in ("2023", "2024")]
    ranking = []
    for name, candidate in CANDIDATES.items():
        if not isinstance(candidate.settings, family):
            continue
        for weight in MIX:
            losses = []
            for group in groups:
                actual = np.asarray([r["actual"] for r in group])
                predictions = np.asarray([blend(r, name, weight) for r in group])
                losses.append(float(100 * np.abs(predictions - actual).sum() / actual.sum()))
            ranking.append({"model": name, "weight": weight, "year_wape_pct": losses,
                            "score": float(np.mean(losses))})
    # Equal-year WAPE, with exact ties favoring smaller model corrections, then the simpler variant.
    ranking.sort(key=lambda c: (c["score"], c["weight"], list(CANDIDATES).index(c["model"])))
    return ranking[0], ranking


def apply_choices(rows, picks):
    for row in rows:
        for family, pick in picks.items():
            row[family + "_selected"] = blend(row, pick["model"], pick["weight"])


def summarize(rows, names):
    result = metrics(rows, names)
    for key, values in result.items():
        pairs = [(r[key], r["actual"]) for r in rows if r.get(key) is not None and r["actual"] is not None]
        values["months_under"] = sum(a < b for a, b in pairs)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", default="auto", choices=("auto", "mps", "cpu"))
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    device = select_device(args.device)
    torch.set_num_threads(1)
    panel = load_panel()
    observed, production, features = panel
    development_length = observed.index(CUTOFF) + 1
    development_panel = (observed[:development_length], production[:development_length], features[:development_length])
    development = []
    for year in (2022, 2023):
        development.extend(project(development_panel, year, CANDIDATES, device, CUTOFF))
        print(f"Development origin {year}-09 complete", flush=True)
    picks, ranking = {}, {}
    for family, settings in (("lstm", LSTMSettings), ("tree", TreeSettings)):
        picks[family], ranking[family] = choose(development, settings)
    print("Locked choices:", picks, flush=True)
    selected_names = list(dict.fromkeys(["lstm_original", "tree_original", *(v["model"] for v in picks.values())]))
    apply_choices(development, picks)
    # Only after choices are frozen do we evaluate the previously reported 21 target months.
    secondary = []
    for year in SECONDARY_ORIGINS:
        secondary.extend(project(panel, year, selected_names, device, observed[-1]))
    future = project(panel, 2026, selected_names, device, (2027, 12))
    for rows, phase in ((secondary, "secondary"), (future, "forecast")):
        apply_choices(rows, picks)
        for row in rows:
            row["phase"] = phase
    policy_forecasts(secondary + future)
    names = [*selected_names, "lstm_selected", "tree_selected", "seasonal_mean", "seasonal_naive", "existing_prebuy_replay"]
    scores = {"development": summarize(development, names), "secondary": summarize(secondary, names)}
    for y in (2025, 2026):
        scores[str(y)] = summarize([r for r in secondary if r["target_month"].startswith(str(y))], names)
    report = {
        "selection_target_through": series.ym(CUTOFF), "dev_target_months": len(development),
        "selection_objective": "mean of 2023 and Jan-Sep 2024 WAPE, ties favor smaller correction then simpler model",
        "secondary_target_months": len(secondary), "secondary_status": "reused comparison period, not a new blind test",
        "device": device, "torch_version": str(torch.__version__), "mps_built": torch.backends.mps.is_built(),
        "mps_available": torch.backends.mps.is_available(), "seeds": SEEDS,
        "settings": {name: asdict(candidate) for name, candidate in CANDIDATES.items()},
        "residual_weights": MIX, "choices": picks, "development_ranking": ranking, "scores": scores,
        "total_forecast_2027_units": {m: sum(r[m] for r in future) for m in names if m in future[0]},
    }
    dest = args.output_dir
    dest.mkdir(parents=True, exist_ok=True)
    csv_report(dest / "secondary_forecasts.csv", secondary)
    csv_report(dest / "forecast_2027.csv", future)
    (dest / "tuning.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps(scores["secondary"], ensure_ascii=False))


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""과거 검증(rolling-origin backtest): 과거 여러 시점에서 그때 알던 자료만으로 예측해 보고 실제와 비교한다.

사다리 표(단계별 WAPE·Bias)가 발표의 핵심 근거가 된다.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .core import P, Tables, bias, wape
from .models import FINAL, STEPS, aggregate, forecast_ladder


def actuals(T: Tables, keys) -> pd.Series:
    """keys × 월 실적(정상 판매)."""
    return aggregate(T.sales, list(keys)).set_index(list(keys) + ["월"])["톤"]


def default_origins(T: Tables, n: int = 18, min_history: int = 24) -> list:
    """마지막 실적 달 직전까지, 최근 n개 원점(앞쪽 min_history개월은 학습용으로 남긴다)."""
    first, last = T.sales["월"].min(), T.sales["월"].max()
    start = max(first + min_history, last - n)
    return list(pd.period_range(start, last - 1, freq="M"))


def rolling(T: Tables, origins=None, keys=("예측단위", "제품군"), horizons=(1, 2, 3), forecaster=None, progress=False) -> pd.DataFrame:
    """원점마다 예측하고 실적을 붙인다. 실적이 아직 없는 대상월은 뺀다.

    forecaster(T, origin, keys, horizons) -> DataFrame 를 넘기면 사다리 대신 그것을 검증한다.
    """
    keys = list(keys)
    origins = [P(o) for o in (default_origins(T) if origins is None else origins)]
    act = actuals(T, keys)
    last = T.sales["월"].max()
    fc = forecaster or (lambda T_, o, k, h: forecast_ladder(T_, o, k, h))
    rows = []
    for i, o in enumerate(origins):
        r = fc(T, o, keys, horizons)
        r = r[r["대상월"] <= last].copy()
        r.insert(0, "원점", o)
        idx = pd.MultiIndex.from_frame(r[keys + ["대상월"]])
        r["실적"] = act.reindex(idx).fillna(0.0).values
        rows.append(r)
        if progress:
            print(f"\r과거 검증 {i + 1}/{len(origins)} ({o})", end="", flush=True)
    if progress:
        print()
    return pd.concat(rows, ignore_index=True)


def wape_by(df: pd.DataFrame, pred: str, by, act: str = "실적") -> pd.Series:
    """묶음별 WAPE(%) — groupby.apply 없이 계산(판다스 버전 차이에 안전)."""
    err = (df[pred] - df[act]).abs().groupby([df[b] for b in ([by] if isinstance(by, str) else by)]).sum()
    tot = df[act].groupby([df[b] for b in ([by] if isinstance(by, str) else by)]).sum()
    return (err / tot.where(tot != 0) * 100)


def ladder_table(bt: pd.DataFrame, steps=None) -> pd.DataFrame:
    """단계별 WAPE·Bias(%)와 차수별 WAPE. '원점평균'은 원점마다 잰 WAPE의 평균이다."""
    steps = [s for s in (steps or STEPS + [FINAL]) if s in bt.columns]
    if steps and steps[-1] == FINAL and len(steps) > 1 and np.allclose(bt[FINAL], bt[steps[-2]]):
        steps = steps[:-1]  # 최종값이 마지막 단계와 같으면 한 번만 보여 준다
    rows = []
    for s in steps:
        row = {"단계": s, "WAPE": wape(bt[s], bt["실적"]) * 100, "Bias": bias(bt[s], bt["실적"]) * 100}
        for h, v in wape_by(bt, s, "차수").items():
            row[f"M+{h}"] = v
        row["원점평균"] = float(wape_by(bt, s, "원점").mean())
        rows.append(row)
    t = pd.DataFrame(rows)
    t["개선(앞 단계 대비)"] = -t["WAPE"].diff()
    return t.round(1)


def breakdown(bt: pd.DataFrame, by, steps=None) -> pd.DataFrame:
    """묶음별(예: 예측단위, 제품군, 차수) WAPE(%)와 실적 합계."""
    steps = [s for s in (steps or ["전년동월", "계절지수", FINAL]) if s in bt.columns]
    out = pd.DataFrame({s: wape_by(bt, s, by) for s in steps})
    out["실적합계"] = bt["실적"].groupby([bt[b] for b in ([by] if isinstance(by, str) else by)]).sum()
    return out.round(1).sort_values("실적합계", ascending=False)


def step_gain(bt: pd.DataFrame, step: str, prev: str, by) -> pd.DataFrame:
    """한 단계가 어디서 좋아지고 어디서 나빠졌는지(단계 추가의 부작용 점검)."""
    g = pd.DataFrame({"이전": wape_by(bt, prev, by), "이후": wape_by(bt, step, by)})
    g["실적합계"] = bt["실적"].groupby([bt[b] for b in ([by] if isinstance(by, str) else by)]).sum()
    g["변화"] = g["이후"] - g["이전"]
    return g.round(1).sort_values("변화")

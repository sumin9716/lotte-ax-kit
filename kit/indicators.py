# -*- coding: utf-8 -*-
"""외부 지표: 그 시점에 실제로 알 수 있었던 값만 쓰기(as-of)와 선행성 점검.

지표는 발표가 늦다. 예측 원점에 아직 발표되지 않은 달의 값을 쓰면 과거 검증 점수가 부풀려진다.
indicators 테이블: 지표, 기준월, 값, 발표월
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .core import P, Tables


def known_at(T: Tables, origin) -> pd.DataFrame:
    """원점까지 발표된 값만 남긴 넓은 표(행: 기준월, 열: 지표)."""
    ind = T.indicators
    o = P(origin)
    k = ind[ind["발표월"] <= o]
    return k.pivot_table(index="기준월", columns="지표", values="값", aggfunc="last").sort_index()


def publication_lag(T: Tables) -> pd.Series:
    """지표별 발표 지연(개월). 예측에 쓸 수 있는 최소 시차 = 발표 지연 + 예측 차수."""
    ind = T.indicators
    return ((ind["발표월"] - ind["기준월"]).map(lambda d: d.n)).groupby(ind["지표"]).max().rename("발표지연")


def lag_screen(T: Tables, by: str | None = "제품군", max_lag: int = 6, min_n: int = 18, horizon: int = 1) -> pd.DataFrame:
    """판매 전년비 증가율과 지표 전년비 증가율(시차 0~max_lag)의 상관을 잰다.

    '쓸 수 있음'은 시차가 발표 지연 + horizon 이상일 때만 참이다(그보다 짧은 시차는 예측 시점에 값이 없다).
    상관은 선행성의 단서일 뿐이다. 실제로 쓰려면 사다리에 한 단계로 넣고 과거 검증으로 확인한다.
    """
    s = T.sales[T.sales["구분"].fillna("정상") == "정상"] if "구분" in T.sales.columns else T.sales
    groups = {"전체": s} if by is None else {g: d for g, d in s.groupby(by)}
    wide = T.indicators.pivot_table(index="기준월", columns="지표", values="값", aggfunc="last").sort_index()
    lag_pub = publication_lag(T)
    rows = []
    for g, d in groups.items():
        y = d.groupby("월")["톤"].sum().sort_index()
        y = y.reindex(pd.period_range(y.index.min(), y.index.max(), freq="M"), fill_value=0.0)
        gy = np.log(y.where(y > 0)).diff(12)
        for col in wide.columns:
            x = wide[col].reindex(gy.index)
            gx = np.log(x.where(x > 0)).diff(12)
            for lag in range(0, max_lag + 1):
                pair = pd.concat([gy, gx.shift(lag)], axis=1).dropna()
                if len(pair) < min_n:
                    continue
                c = float(pair.iloc[:, 0].corr(pair.iloc[:, 1]))
                rows.append({"묶음": g, "지표": col, "시차": lag, "상관": c, "표본": len(pair),
                             "쓸 수 있음": lag >= int(lag_pub.get(col, 0)) + horizon})
    out = pd.DataFrame(rows)
    if not len(out):
        return out
    out["상관절대값"] = out["상관"].abs()
    return out.sort_values(["묶음", "상관절대값"], ascending=[True, False]).round(3)


def best_leads(screen: pd.DataFrame, top: int = 3, min_abs: float = 0.4) -> pd.DataFrame:
    """묶음마다 '쓸 수 있는' 시차 중 상관이 큰 지표를 고른다."""
    ok = screen[screen["쓸 수 있음"] & (screen["상관절대값"] >= min_abs)]
    return ok.groupby("묶음", group_keys=False).head(top).reset_index(drop=True)

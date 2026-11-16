# -*- coding: utf-8 -*-
"""가정 바꾸기(what-if): 표준 테이블을 복사해 가정을 넣는다. 원본 테이블은 건드리지 않는다."""
from __future__ import annotations

import pandas as pd

from .core import P, Tables
from .models import FINAL


def scenario_tables(T: Tables, origin, family, price_change_pct=None, price_apply_month=None, plan_change_pct=None,
                    plan_customer=None) -> tuple[Tables, list[str]]:
    o = P(origin)
    T2, notes = Tables(T), []
    if price_change_pct is not None:
        u = P(price_apply_month) if price_apply_month else o + 2
        add = pd.DataFrame([{"공지월": o, "적용월": u, "제품군": family, "변동률": price_change_pct / 100}])
        base = T.price_notice if T.has("price_notice") else add.iloc[0:0]
        T2["price_notice"] = pd.concat([base, add], ignore_index=True)
        notes.append(f"{family} 가격 {price_change_pct:+.1f}% 변동을 {o}에 공지하고 {u}에 적용한다고 가정")
    if plan_change_pct is not None and T.has("plan"):
        pl = T.plan.copy()
        m = (pl["작성월"] == o) & (pl["대상월"] > o)
        if plan_customer:
            m &= pl["End Customer"] == plan_customer
        pl.loc[m, "계획수량"] = pl.loc[m, "계획수량"] * (1 + plan_change_pct / 100)
        T2["plan"] = pl
        notes.append(f"{plan_customer or '모든 고객'}의 {o} 작성 생산계획을 {plan_change_pct:+.1f}% 바꾼다고 가정({int(m.sum())}행)")
    return T2, notes


def apply_supply_cap(fc: pd.DataFrame, month: str, ratio: float, col: str = FINAL) -> tuple[pd.DataFrame, str]:
    """공급 제약 달에는 ratio만큼만 출하하고, 못 나간 물량은 다음 달(예측 기간 안이면)로 넘긴다."""
    d = fc.copy()
    t = P(month)
    nxt = str(t + 1)
    moved_total = 0.0
    for i in d.index[d["대상월"] == str(t)]:
        moved = d.at[i, col] * (1 - ratio)
        d.at[i, col] -= moved
        moved_total += moved
        key = [c for c in d.columns if c not in ("대상월", col, "차수")]
        j = d.index[(d["대상월"] == nxt) & (d[key] == d.loc[i, key]).all(axis=1)]
        if len(j):
            d.at[j[0], col] += moved
    return d, f"{month} 출하 가능 비율 {ratio:.0%} 가정: {moved_total:,.0f}톤이 다음 달로 이월"

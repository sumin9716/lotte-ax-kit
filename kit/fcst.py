# -*- coding: utf-8 -*-
"""영업 FCST 진단·보정.

1) 진단: 담당자×차수, 그리고 상황(12월, 1~3월, 가격 인상 전월, 공급 이슈 달)별 정확도와 편향
2) 편향 보정: 원점 직전 12개월의 (실적 ÷ FCST)를 담당자×차수별로 곱한다
3) 선별 결합: 과거 검증에서 모형보다 정확했던 담당자의 FCST만 섞는다(FVA, 부가가치가 확인된 경우만)
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .core import P, Tables, bias, wape
from .models import FINAL, forecast_ladder

KEYS = ["거래처코드", "제품군"]


def apply_merges(T: Tables) -> Tables:
    """거래처 통합 이력(customer_merge: 구코드, 신코드, 적용월)을 판매·FCST·수주잔량에 반영한 사본."""
    T2 = Tables(T)
    if not T.has("customer_merge"):
        return T2
    mp = dict(zip(T.customer_merge["구코드"], T.customer_merge["신코드"]))
    for name in ("sales", "fcst", "backlog"):
        if T.has(name) and "거래처코드" in T[name].columns:
            df = T[name].copy()
            df["원거래처코드"] = df["거래처코드"]
            df["거래처코드"] = df["거래처코드"].replace(mp)
            T2[name] = df
    return T2


def with_actuals(T: Tables, keys=KEYS) -> pd.DataFrame:
    """FCST 이력에 실적을 붙인다(실적이 마감된 대상월만)."""
    s = T.sales[T.sales["구분"].fillna("정상") == "정상"] if "구분" in T.sales.columns else T.sales
    act = s.groupby(list(keys) + ["월"])["톤"].sum().rename("실적").reset_index().rename(columns={"월": "대상월"})
    last = s["월"].max()
    fc = T.fcst[T.fcst["대상월"] <= last]
    # 같은 키가 여러 행(그레이드 단위 등)이면 먼저 합산한다. 그대로 붙이면 실적이 행마다 붙어 부풀어진다(리허설에서 1.75배)
    by = [c for c in fc.columns if c != "FCST_톤"]
    fc = fc.groupby(by, as_index=False, dropna=False)["FCST_톤"].sum(min_count=1)
    h = fc.merge(act, on=list(keys) + ["대상월"], how="left")
    h["실적"] = h["실적"].fillna(0.0)
    return h


def _score(d: pd.DataFrame, pred="FCST_톤") -> pd.Series:
    return pd.Series({"WAPE%": wape(d[pred], d["실적"]) * 100, "Bias%": bias(d[pred], d["실적"]) * 100,
                      "FCST합계": d[pred].sum(), "실적합계": d["실적"].sum(), "행": len(d)})


def diagnose(T: Tables, h: pd.DataFrame | None = None) -> dict:
    """담당자별 정확도·편향과 상황별 편향 표를 돌려준다."""
    h = with_actuals(T) if h is None else h
    out = {}
    rows = [{"담당자": r, "차수": k, **_score(g)} for (r, k), g in h.groupby(["담당자", "차수"])]
    out["담당자x차수"] = pd.DataFrame(rows).round(1)
    sit = {"12월 대상": h["대상월"].map(lambda m: m.month == 12),
           "1~3월 대상": h["대상월"].map(lambda m: m.month in (1, 2, 3))}
    if T.has("price_notice"):
        up = T.price_notice[T.price_notice["변동률"] > 0]
        pre = set(zip(up["적용월"] - 1, up["제품군"]))
        sit["가격 인상 적용 전월"] = pd.Series([(m, f) in pre for m, f in zip(h["대상월"], h["제품군"])], index=h.index)
        post = set(zip(up["적용월"], up["제품군"]))
        sit["가격 인상 적용월"] = pd.Series([(m, f) in post for m, f in zip(h["대상월"], h["제품군"])], index=h.index)
    if T.has("supply_issue"):
        iss = set(zip(T.supply_issue["발생월"], T.supply_issue["제품군"]))
        sit["공급 제약 달"] = pd.Series([(m, f) in iss for m, f in zip(h["대상월"], h["제품군"])], index=h.index)
    rows = []
    m1 = h[h["차수"] == 1]
    for name, mask in sit.items():
        d = m1[mask.loc[m1.index]]
        for r, g in d.groupby("담당자"):
            rows.append({"상황": name, "담당자": r, "Bias%(M+1)": bias(g["FCST_톤"], g["실적"]) * 100, "행": len(g)})
    out["상황별"] = pd.DataFrame(rows).round(1)
    if len(out["상황별"]):
        out["상황별_표"] = out["상황별"].pivot(index="담당자", columns="상황", values="Bias%(M+1)")
    return out


def debias_factors(h: pd.DataFrame, origin, window: int = 12, clip=(0.5, 1.5)) -> dict:
    """원점 직전 window개월 대상월의 (실적 ÷ FCST), 담당자×차수별."""
    o = P(origin)
    past = h[(h["대상월"] <= o) & (h["대상월"] > o - window)]
    g = past.groupby(["담당자", "차수"])[["실적", "FCST_톤"]].sum()
    r = (g["실적"] / g["FCST_톤"].where(g["FCST_톤"] > 0)).clip(*clip)
    return r.dropna().to_dict()


def rep_debiased(T: Tables, h: pd.DataFrame, origin, keys=KEYS) -> pd.DataFrame:
    """원점에 제출된 FCST와 편향 보정값(거래처×제품군×대상월, 담당자)."""
    o = P(origin)
    f = debias_factors(h, o)
    cur = T.fcst[T.fcst["작성월"] == o].copy()
    cur["편향보정"] = [v * f.get((r, k), 1.0) for v, r, k in zip(cur["FCST_톤"], cur["담당자"], cur["차수"])]
    # 한 대상에 담당자가 둘 이상이면(인수인계 달) 합치고, 물량이 큰 담당자를 대표로 둔다
    cur = cur.sort_values("FCST_톤", ascending=False)
    return cur.groupby(list(keys) + ["대상월", "차수"], as_index=False).agg(
        담당자=("담당자", "first"), FCST_톤=("FCST_톤", "sum"), 편향보정=("편향보정", "sum"))


def backtest(T: Tables, origins, keys=KEYS, model=None) -> pd.DataFrame:
    """원점마다 담당자 FCST(편향 보정)와 모형 예측을 나란히 놓고 실적을 붙인다."""
    model = model or (lambda T_, o: forecast_ladder(T_, o, keys))
    h = with_actuals(T, keys)
    act = h.groupby(list(keys) + ["대상월"])["실적"].first()
    rows = []
    for o in origins:
        o = P(o)
        rep = rep_debiased(T, h, o, keys)
        m = model(T, o)[list(keys) + ["대상월", "차수", FINAL]].rename(columns={FINAL: "모형"})
        j = rep.merge(m, on=list(keys) + ["대상월", "차수"], how="inner")
        j = j[j["대상월"] <= h["대상월"].max()]
        j["실적"] = act.reindex(pd.MultiIndex.from_frame(j[list(keys) + ["대상월"]])).fillna(0.0).values
        j.insert(0, "원점", o)
        rows.append(j)
    return pd.concat(rows, ignore_index=True)


def fva_weights(bt: pd.DataFrame) -> pd.DataFrame:
    """담당자별로 FCST(편향 보정)와 모형의 과거 정확도를 비교해 결합 가중치를 정한다.

    가중치(전원): 오차제곱합의 역수 비율. 가중치(선별): 담당자 WAPE가 모형보다 낮을 때만 그 값, 아니면 0.
    """
    rows = []
    for r, d in bt.groupby("담당자"):
        sse_r, sse_m = ((d["편향보정"] - d["실적"]) ** 2).sum(), ((d["모형"] - d["실적"]) ** 2).sum()
        w = (1 / max(sse_r, 1e-9)) / (1 / max(sse_r, 1e-9) + 1 / max(sse_m, 1e-9))
        wr, wm = wape(d["편향보정"], d["실적"]) * 100, wape(d["모형"], d["실적"]) * 100
        rows.append({"담당자": r, "WAPE_담당자(보정)": wr, "WAPE_모형": wm, "WAPE_담당자(원본)": wape(d["FCST_톤"], d["실적"]) * 100,
                     "가중치(전원)": w, "가중치(선별)": w if wr < wm else 0.0, "행": len(d)})
    return pd.DataFrame(rows).set_index("담당자").round(3)


def combine(rep: pd.DataFrame, model: pd.DataFrame, weights: dict, keys=KEYS) -> pd.DataFrame:
    """담당자 FCST(편향 보정)와 모형을 가중 결합한다. 한쪽만 있으면 있는 쪽을 쓴다."""
    k = list(keys) + ["대상월"]
    r = rep.sort_values("FCST_톤", ascending=False).groupby(k, as_index=False).agg(
        담당자=("담당자", "first"), FCST_톤=("FCST_톤", "sum"), 편향보정=("편향보정", "sum"))
    m = r.merge(model[k + [FINAL]].rename(columns={FINAL: "모형"}), on=k, how="outer")
    w = m["담당자"].map(weights).fillna(0.0)
    both = m["편향보정"].notna() & m["모형"].notna()
    m["보정FCST"] = np.where(both, w * m["편향보정"].fillna(0) + (1 - w) * m["모형"].fillna(0),
                           np.where(m["모형"].notna(), m["모형"], m["편향보정"]))
    m["가중치"] = np.where(both, w, np.where(m["모형"].notna(), 0.0, 1.0))
    return m

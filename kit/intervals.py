# -*- coding: utf-8 -*-
"""예측 구간(P10~P90)과 경고.

과거 검증에서 나온 실제÷예측 비율의 분포로 구간을 만든다. 계열마다 흔들림이 다르므로
계열별 오차 크기로 나눠 표준화한 뒤 분위수를 잡고, 다시 계열 크기만큼 곱해 돌려놓는다.
가격 공지·공급 이슈·스펙 전환·연말연초처럼 '사건'이 걸린 달은 따로 분위수를 잡는다(표본이 모자라면 넓힌다).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .core import P, Tables, coverage
from .models import FINAL

FLOOR = 0.05  # 실적 0을 로그로 다루기 위한 하한(예측의 5%)
QUIET_EVENTS = {"연말·연초 재고 조정 시기"}  # 구간에는 반영하지만 경고 목록에는 올리지 않는 사건


# ------------------------------------------------------------------ 사건 표시
def event_flags(T: Tables, df: pd.DataFrame, keys, origin=None) -> pd.Series:
    """행마다 '왜 평소보다 불확실한지'를 문장으로 붙인다. 빈 문자열이면 평소 달."""
    keys = list(keys)
    notices = T.price_notice if T.has("price_notice") else None
    issues = T.supply_issue if T.has("supply_issue") else None
    spec = T.spec if T.has("spec") else None
    first = T.sales.groupby(keys)["월"].min() if all(k in T.sales.columns for k in keys) else None
    out = []
    for row in df.to_dict("records"):
        o = P(row.get("원점", origin))
        t = P(row["대상월"])
        f = row.get("제품군")
        why = []
        if notices is not None and f is not None:
            ng = notices[(notices["제품군"] == f) & (notices["공지월"] <= o)]
            for u, pct in zip(ng["적용월"], ng["변동률"]):
                if t == u - 1:
                    why.append(f"가격 {'인상' if pct > 0 else '인하'} 전월({pct:+.0%} 공지)")
                if t == u:
                    why.append(f"가격 변동 적용월({pct:+.0%})")
        if issues is not None and f is not None:
            hit = issues[(issues["제품군"] == f) & (issues["발생월"] == o)]
            if len(hit) and t == o + 1:
                why.append("원점 달 공급 제약(이월 물량)")
        if t.month in (12, 1):
            why.append("연말·연초 재고 조정 시기")
        if spec is not None and "예측단위" in row and f is not None:
            sp = spec[(spec["End Customer"] == row["예측단위"]) & (spec["제품군"] == f)]
            for s, e in zip(sp.get("시작월", []), sp.get("종료월", [])):
                if (isinstance(s, pd.Period) and o < s <= t) or (isinstance(e, pd.Period) and o <= e < t):
                    why.append("스펙 전환·점유율 변화 진행 중")
                    break
        if first is not None:
            k = tuple(row[c] for c in keys)
            st = first.get(k if len(k) > 1 else k[0])
            if st is not None and (o - st).n < 24:
                why.append("이력 2년 미만")
        out.append(", ".join(dict.fromkeys(why)))
    return pd.Series(out, index=df.index, name="사건")


# ------------------------------------------------------------------ 구간 맞춤
def _log_ratio(act, pred):
    act, pred = np.asarray(act, float), np.asarray(pred, float)
    ok = pred > 0
    r = np.full(len(pred), np.nan)
    r[ok] = np.log(np.maximum(act[ok], FLOOR * pred[ok]) / pred[ok])
    return r


def _quantiles(d: pd.DataFrame, q, min_n: int) -> dict:
    qs = {}
    for h, gh in d.groupby("차수"):
        base = (float(gh["_z"].quantile(q[0])), float(gh["_z"].quantile(q[1])))
        ge = gh[gh["_ev"]]
        if len(ge) >= min_n:  # 사건이 걸린 달은 평소보다 좁아지지 않게 한다
            ev = (min(base[0], float(ge["_z"].quantile(q[0]))), max(base[1], float(ge["_z"].quantile(q[1]))))
        else:
            ev = (base[0] * 1.25, base[1] * 1.25)
        qs[(int(h), False)], qs[(int(h), True)] = base, ev
    return qs


def _prepare(bt, keys, pred, shrink):
    d = bt.copy()
    d["_r"] = _log_ratio(d["실적"], d[pred])
    d = d.dropna(subset=["_r"])
    pooled = float(np.sqrt(np.mean(d["_r"] ** 2)))
    g = d.groupby(keys)["_r"]
    ms, n = g.apply(lambda x: float(np.mean(x ** 2))), g.size()
    scale = np.sqrt((n * ms + shrink * pooled ** 2) / (n + shrink))  # 표본이 적은 계열은 전체 쪽으로 당긴다
    d["_s"] = [scale.get(k if len(keys) > 1 else k[0], pooled) for k in d[keys].itertuples(index=False, name=None)]
    d["_z"] = d["_r"] / d["_s"]
    d["_ev"] = d["사건"].fillna("").ne("").values if "사건" in d.columns else False
    return d, scale, pooled


def _bounds(df: pd.DataFrame, cal: dict) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """배수를 곱하기 전의 (하한 z, 상한 z, 계열 오차 크기)."""
    keys = cal["keys"]
    sc = np.array([cal["scale"].get(k if len(keys) > 1 else k[0], cal["pooled"]) for k in df[keys].itertuples(index=False, name=None)])
    ev = df["사건"].fillna("").ne("").values if "사건" in df.columns else np.zeros(len(df), bool)
    hmax = max(h for h, _ in cal["q"])
    lo = np.array([cal["q"][(min(int(h), hmax), bool(e))][0] for h, e in zip(df["차수"], ev)])
    hi = np.array([cal["q"][(min(int(h), hmax), bool(e))][1] for h, e in zip(df["차수"], ev)])
    return lo, hi, sc


def calibrate(bt: pd.DataFrame, keys, pred: str = FINAL, q=(0.1, 0.9), min_n: int = 40, shrink: int = 12,
              target: float | None = 0.8) -> dict:
    """과거 검증 결과로 구간 규칙을 만든다.

    1) 계열별 오차 크기로 표준화한 비율의 분위수를 차수·사건 여부별로 잡는다.
    2) target을 주면 '그때까지의 원점만으로 맞춘 구간'이 다음 원점의 실적을 target만큼 담도록 하는 배수를 찾는다.
       같은 자료로 맞추고 재면 포함률이 실제보다 좋게 나오기 때문이다(뒤쪽 절반 원점에서 차례로 점검).
    반환: {'scale': 계열별 오차 크기, 'pooled': 전체 오차 크기, 'q': {(차수, 사건): (하한 z, 상한 z)}, '배수': c}
    bt에 '사건' 열(event_flags)이 있으면 사건 달을 따로 다룬다.
    """
    keys = list(keys)
    d, scale, pooled = _prepare(bt, keys, pred, shrink)
    if d.empty:  # 맞출 수 있는 행이 없다(희소·필터된 자료): 멈추지 말고 넓은 기본 구간(±30%, 정규 80%)을 쓴다
        hs = sorted({int(x) for x in bt["차수"].dropna()}) or [1]
        z = 1.2816
        return {"keys": keys, "scale": {}, "pooled": 0.3, "q": {(h, e): (-z, z) for h in hs for e in (False, True)},
                "배수": 1.0, "n": 0, "기본구간": True}
    cal = {"keys": keys, "scale": scale.to_dict(), "pooled": pooled, "q": _quantiles(d, q, min_n), "배수": 1.0, "n": int(len(d))}
    origins = sorted(bt["원점"].unique())
    if not target or len(origins) < 6:
        return cal
    parts = []
    for o in origins[len(origins) // 2:]:
        # 원점 o에서 실적을 이미 알던 행만 맞추는 데 쓴다(대상월 ≤ o)
        tr, te = bt[(bt["원점"] < o) & (bt["대상월"] <= o)], bt[bt["원점"] == o]
        dt_, sc_, po_ = _prepare(tr, keys, pred, shrink)
        if dt_.empty or te.empty:  # 이 원점에서는 맞출 근거가 없다
            continue
        c_o = {"keys": keys, "scale": sc_.to_dict(), "pooled": po_, "q": _quantiles(dt_, q, min_n)}
        lo, hi, sc = _bounds(te, c_o)
        r = _log_ratio(te["실적"], te[pred])
        ok = ~np.isnan(r)
        parts.append((lo[ok] * sc[ok], hi[ok] * sc[ok], r[ok], te["차수"].to_numpy()[ok]))
    if not parts or not sum(len(p[2]) for p in parts):
        return cal  # 걸어가며 잴 표본이 없으면 배수 1
    lo = np.concatenate([p[0] for p in parts]); hi = np.concatenate([p[1] for p in parts])
    r = np.concatenate([p[2] for p in parts]); h = np.concatenate([p[3] for p in parts])

    def _mult(m):
        if not m.any():
            return 1.0
        # 1 아래로는 줄이지 않는다: 표본이 적은 앞쪽 원점에서 잡은 배수는 좁게 나오기 쉽다
        for c in np.arange(1.0, 3.01, 0.05):
            if np.mean((r[m] >= np.minimum(lo[m], 0) * c) & (r[m] <= np.maximum(hi[m], 0) * c)) >= target:
                break
        return float(round(c, 2))

    # 차수마다 따로 맞춘다(먼 달일수록 오차 분포의 꼬리가 길다). 표본이 모자라면 전체 배수를 쓴다
    overall = _mult(np.ones(len(r), bool))
    cal["배수"] = {int(k): (_mult(h == k) if (h == k).sum() >= min_n else overall) for k in np.unique(h)}
    return cal


def apply(df: pd.DataFrame, cal: dict, pred: str = FINAL) -> pd.DataFrame:
    """예측표에 P10·P50·P90을 붙인다(df에 '사건' 열이 있으면 사건 구간을 쓴다)."""
    out = df.copy()
    lo, hi, s = _bounds(out, cal)
    c = cal.get("배수", 1.0)
    if isinstance(c, dict):  # 차수별 배수(없는 차수는 가장 먼 차수의 배수)
        c = {int(k): v for k, v in c.items()}
        cmax = c[max(c)]
        c = np.array([c.get(int(x), cmax) for x in out["차수"]])
    lo, hi = lo * c, hi * c
    p50 = out[pred].clip(lower=0).values
    out["P50"] = p50
    out["P10"] = p50 * np.exp(np.minimum(lo, 0) * s)
    out["P90"] = p50 * np.exp(np.maximum(hi, 0) * s)
    return out


def coverage_check(bt: pd.DataFrame, keys, split, pred: str = FINAL) -> dict:
    """split 이후 원점마다, 그 원점에서 알 수 있던 과거 검증 결과만으로 구간을 다시 맞추고
    실적이 구간에 든 비율을 잰다(정직한 점검 — 실제 운영처럼 매달 다시 맞추는 방식)."""
    split = P(split)
    train, test = bt[bt["원점"] < split], bt[bt["원점"] >= split]
    parts = []
    for o in sorted(test["원점"].unique()):
        known = bt[(bt["원점"] < o) & (bt["대상월"] <= o)]  # 원점 o 시점에 실적까지 알던 행
        parts.append(apply(test[test["원점"] == o], calibrate(known, keys, pred), pred))
    t = pd.concat(parts)
    by_h = {int(h): coverage(g["P10"], g["P90"], g["실적"]) for h, g in t.groupby("차수")}
    return {"학습 원점": f"{train['원점'].min()}~{train['원점'].max()}", "점검 원점": f"{test['원점'].min()}~{test['원점'].max()}",
            "포함률": coverage(t["P10"], t["P90"], t["실적"]), "차수별": by_h,
            "구간폭÷실적": float((t["P90"] - t["P10"]).sum() / t["실적"].sum())}


# ------------------------------------------------------------------ 경고
def alerts(fc: pd.DataFrame, keys, yoy_limit: float = 0.3, width_limit: float = 0.6, rep: pd.DataFrame | None = None,
           rep_limit: float = 0.2) -> pd.DataFrame:
    """사람이 확인해야 할 예측을 고른다. 이유를 문장으로 붙이고, 물량이 큰 순서로 정렬한다."""
    keys = list(keys)
    d = fc.copy()
    reasons = [[] for _ in range(len(d))]
    for i, row in enumerate(d.to_dict("records")):
        ev = [x for x in str(row.get("사건") or "").split(", ") if x and x not in QUIET_EVENTS]
        if ev:
            reasons[i].append(", ".join(ev))
        ly = row.get("전년동월")
        if ly and ly > 0 and abs(row[FINAL] / ly - 1) > yoy_limit:
            reasons[i].append(f"전년 동월 대비 {row[FINAL] / ly - 1:+.0%}")
        if row.get("P50") and row["P50"] > 0 and (row["P90"] - row["P10"]) / row["P50"] > width_limit:
            reasons[i].append(f"구간이 넓음(±{(row['P90'] - row['P10']) / row['P50'] / 2:.0%})")
    if rep is not None and len(rep):
        j = d[keys + ["대상월"]].merge(rep, on=keys + ["대상월"], how="left")
        for i, (v, r) in enumerate(zip(d[FINAL], j.get("FCST_톤", pd.Series([np.nan] * len(d))))):
            if r == r and v > 0 and abs(r / v - 1) > rep_limit:
                reasons[i].append(f"영업 FCST와 {r / v - 1:+.0%} 차이")
    d["확인 이유"] = [" / ".join(x) for x in reasons]
    d = d[d["확인 이유"] != ""]
    cols = keys + ["대상월", "차수", FINAL] + [c for c in ("P10", "P90", "전년동월") if c in d.columns] + ["확인 이유"]
    return d.sort_values(FINAL, ascending=False)[cols].reset_index(drop=True)

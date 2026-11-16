# -*- coding: utf-8 -*-
"""예측 모형: 기준선 위에 자료를 하나씩 더하는 '사다리'.

  전년동월 → 최근3개월평균 → 계절지수 → +가격공지 → +생산계획 → +공급보정 → +수주잔량

자료(테이블)가 없으면 그 단계는 앞 단계 값을 그대로 물려받는다. 모든 계산은
원점(origin, 실적이 있는 마지막 달)까지 알 수 있었던 정보만 쓴다.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .core import P, Tables

STEPS = ["전년동월", "최근3개월평균", "계절지수", "+가격공지", "+생산계획", "+공급보정", "+수주잔량"]
FINAL = "예측"
STEP_NOTES = {
    "전년동월": "작년 같은 달 실적(비교용 기준선)",
    "최근3개월평균": "최근 3개월 평균(비교용 기준선)",
    "계절지수": "최근 6개월의 계절 조정 수준 × 그달의 계절지수",
    "+가격공지": "가격 변동 공지 전월의 선구매와 적용월의 반동을 과거 공지들로 추정해 반영",
    "+생산계획": "고객 생산계획(차수별 낙관 편향 제거) × 원단위 × 점유율 환산값을 오차가 작은 쪽에 무게를 두어 결합",
    "+공급보정": "과거 공급 차질 달의 출하를 주문 기준으로 되돌려 다시 맞추고, 원점 달에 밀린 물량은 다음 달에 더함",
    "+수주잔량": "월말 수주잔량 ÷ 과거 (수주잔량/다음 달 출하) 비율로 다음 달(M+1) 출하를 추정해 결합",
}


# ------------------------------------------------------------------ 기본 부품
def seas_idx(y: pd.Series) -> pd.Series:
    """12개월 중심 이동평균 대비 비율의 월별 평균(1~12). 자료가 부족하거나 0이 많으면 1.0."""
    flat = pd.Series(1.0, index=range(1, 13))
    if len(y) < 24 or (y.tail(24) <= 0).mean() > 0.2:
        return flat
    ma = y.rolling(12, center=True, min_periods=12).mean()
    ratio = (y / ma.where(ma > 0)).replace([np.inf, -np.inf], np.nan).dropna()
    if ratio.empty:
        return flat
    si = ratio.groupby(ratio.index.month).mean().reindex(range(1, 13)).fillna(1.0)
    return si / si.mean()


def seasonal_forecast(y: pd.Series, origin, horizons) -> dict:
    """최근 6개월의 계절 조정 수준 × 계절지수."""
    y = y[y.index <= origin]
    if len(y) < 24 or y.tail(12).sum() <= 0:
        lvl = float(y.tail(3).mean()) if len(y) else 0.0
        return {origin + h: lvl for h in horizons}
    si = seas_idx(y)
    recent = y.tail(6)
    level = float((recent.values / np.array([si[m] for m in recent.index.month])).mean())
    return {origin + h: float(level * si[(origin + h).month]) for h in horizons}


def event_features(notices: pd.DataFrame | None, month, origin) -> tuple[float, float]:
    """가격 공지 신호. pre: 적용 전월(선구매), post: 적용월(반동). 원점까지 공지된 것만 쓴다."""
    pre = post = 0.0
    if notices is None:
        return pre, post
    for a, u, pct in zip(notices["공지월"], notices["적용월"], notices["변동률"]):
        if a > origin:
            continue
        if month == u - 1:
            pre += pct
        if month == u:
            post += pct
    return pre, post


def fit_log_linear(y, x, feats, fut_x, fut_feats, min_n=18, fixed_slope=False):
    """log(y) = a + b·log(x) + c·feats 를 약한 규제의 최소제곱으로 맞춘다. (예측값, 잔차 크기) 또는 None."""
    y, x = np.asarray(y, float), np.asarray(x, float)
    ok = np.isfinite(y) & np.isfinite(x) & (y > 0) & (x > 0)
    if ok.sum() < min_n:
        return None
    cols = [np.ones(ok.sum())] + ([] if fixed_slope else [np.log(x[ok])]) + [np.asarray(f, float)[ok] for f in feats]
    X = np.column_stack(cols)
    target = np.log(y[ok]) - (np.log(x[ok]) if fixed_slope else 0.0)
    lam = np.eye(X.shape[1]) * 1e-3
    lam[0, 0] = 0
    beta = np.linalg.solve(X.T @ X + lam, X.T @ target)
    resid = target - X @ beta
    raw_x = np.asarray(fut_x, float)
    fut_x = np.where(raw_x > 0, raw_x, 1.0)  # 기준값이 0이면(끊긴 계열) 예측도 0
    colsf = [np.ones(len(fut_x))] + ([] if fixed_slope else [np.log(fut_x)]) + [np.asarray(f, float) for f in fut_feats]
    pred = np.exp(np.column_stack(colsf) @ beta + (np.log(fut_x) if fixed_slope else 0.0))
    pred = np.where(raw_x > 0, pred, 0.0)
    return pred, float(resid.std(ddof=min(X.shape[1], len(resid) - 1)))


def log_rmse(actual, est, min_n=6):
    """추정값의 과거 로그 오차 크기. 표본이 부족하면 None."""
    e = np.array([np.log(a / v) for a, v in zip(actual, est) if a == a and v == v and a > 0 and v > 0])
    return float(np.sqrt(np.mean(e ** 2))) if len(e) >= min_n else None


def _blend(pred_a, sd_a, pred_b, sd_b):
    """오차가 작은 쪽에 더 큰 비중을 준다(분산의 역수 가중)."""
    wa = (1 / max(sd_a, 1e-3) ** 2) / (1 / max(sd_a, 1e-3) ** 2 + 1 / max(sd_b, 1e-3) ** 2)
    return wa * pred_a + (1 - wa) * pred_b, wa


# ------------------------------------------------------------------ 집계와 보정
def aggregate(sales: pd.DataFrame, keys: list[str], origin=None) -> pd.DataFrame:
    s = sales if origin is None else sales[sales["월"] <= origin]
    if "구분" in s.columns:
        s = s[s["구분"].fillna("정상") == "정상"]
    return s.groupby(keys + ["월"], as_index=False)["톤"].sum()


def adjust_supply(agg: pd.DataFrame, issues: pd.DataFrame, origin, keys: list[str]):
    """공급 제약 달의 출하를 주문 기준으로 되돌린다.

    제약 달 출하 ÷ 출하가능비율을 그 달 물량으로 보고, 밀린 물량은 다음 달에서 뺀다.
    제약 달이 원점이면 밀린 물량은 아직 출하 전이므로 따로 돌려준다(M+1 예측에 더한다).
    """
    gi = keys.index("제품군")
    a = agg.set_index(keys + ["월"])["톤"].copy()
    carry = {}
    for m, f, rho in zip(issues["발생월"], issues["제품군"], issues["출하가능비율"]):
        if m > origin or not (0 < rho < 1):
            continue
        for k in [k for k in a.index if k[gi] == f and k[-1] == m]:
            moved = a[k] * (1 / rho - 1)
            a[k] += moved
            nxt = k[:-1] + (m + 1,)
            if m == origin:
                carry[k[:-1]] = carry.get(k[:-1], 0.0) + moved
            elif nxt in a.index:
                a[nxt] = max(a[nxt] - moved, 0.0)
    return a.reset_index(), carry


# ------------------------------------------------------------------ 생산계획 신호
def _missing(v) -> bool:
    return v is None or v is pd.NaT or (isinstance(v, float) and np.isnan(v))


class PlanSignal:
    """고객 생산계획 × 원단위 × 점유율 → 소재 수요 환산. 차수별 낙관 편향을 먼저 걷어 낸다."""

    def __init__(self, T: Tables, origin):
        pl = T.plan[T.plan["작성월"] <= origin].copy()
        pl["h"] = [(t - a).n for a, t in zip(pl["작성월"], pl["대상월"])]
        ac = T.prod_actual[T.prod_actual["월"] <= origin]
        j = pl[pl["대상월"] <= origin].merge(ac, left_on=["대상월", "End Customer", "모델군"], right_on=["월", "End Customer", "모델군"])
        self.debias = (j["생산실적"] / j["계획수량"]).groupby(j["h"]).mean().to_dict() if len(j) else {}
        self.lu: dict = {}  # (End Customer, 작성월, 대상월) -> {모델군: 편향 보정 계획}
        for e, m, a, t, v, h in zip(pl["End Customer"], pl["모델군"], pl["작성월"], pl["대상월"], pl["계획수량"], pl["h"]):
            self.lu.setdefault((e, a, t), {})[m] = v * self.debias.get(h, 1.0)
        sp = T.spec.dropna(subset=["원단위", "점유율"]).copy()
        if "등록월" in sp.columns:  # 스펙 정보가 기록된 달. 원점 뒤에 알게 된 변경은 쓰지 않는다
            sp = sp[sp["등록월"].isna() | (sp["등록월"] <= origin)]
        for c in ("시작월", "종료월"):
            if c not in sp.columns:
                sp[c] = pd.NaT
        self.spec = {k: g for k, g in sp.groupby(["End Customer", "제품군"])}
        self.units = set(sp["End Customer"])

    def implied(self, ec, fam, target, made_at):
        rows, lu = self.spec.get((ec, fam)), self.lu.get((ec, made_at, target))
        if rows is None or lu is None:
            return None
        tot = 0.0
        for model, kg, share, s, e in zip(rows["모델군"], rows["원단위"], rows["점유율"], rows["시작월"], rows["종료월"]):
            if (not _missing(s) and target < s) or (not _missing(e) and target > e):
                continue  # 이 달에는 적용되지 않는 스펙
            if model not in lu:
                return None
            tot += lu[model] * kg * share
        return tot if tot > 0 else None


# ------------------------------------------------------------------ 수주잔량 신호
def backlog_by_customer(T: Tables, origin, min_n=6) -> dict:
    """거래처×제품군별로 월말 수주잔량에서 다음 달 출하를 추정한다.

    (수주잔량 ÷ 다음 달 출하)의 과거 중앙값으로 나눈다. {(거래처, 제품군): Series[대상월 → 추정]}
    """
    bl = T.backlog[T.backlog["기준월"] <= origin].groupby(["기준월", "거래처코드", "제품군"], as_index=False)["수주잔량_톤"].sum()
    cf = aggregate(T.sales, ["거래처코드", "제품군"], origin).set_index(["거래처코드", "제품군", "월"])["톤"]
    out = {}
    for (c, f), g in bl.groupby(["거래처코드", "제품군"]):
        b = g.set_index("기준월")["수주잔량_톤"]
        ratios = [b[m] / cf[(c, f, m + 1)] for m in b.index if m < origin and (c, f, m + 1) in cf.index and cf[(c, f, m + 1)] > 0 and b[m] > 0]
        if len(ratios) < min_n or origin not in b.index:
            continue
        est = b / float(np.median(ratios))
        est.index = est.index + 1
        out[(c, f)] = est
    return out


def backlog_signal(T: Tables, origin, keys: list[str]) -> dict:
    """거래처 단위 추정을 최근 6개월 판매 비중으로 예측 단위에 나눠 담는다.

    {단위 키: (원점+1 추정값, 과거 추정 Series)}. 수주잔량이 그 단위 물량의 90% 이상을 덮을 때만 쓴다.
    """
    s = T.sales[(T.sales["월"] <= origin) & (T.sales["월"] > origin - 6)]
    if "구분" in s.columns:
        s = s[s["구분"].fillna("정상") == "정상"]
    part = s.groupby(["거래처코드", "제품군"] + [k for k in keys if k not in ("거래처코드", "제품군")])["톤"].sum()
    by_cf = s.groupby(["거래처코드", "제품군"])["톤"].sum()
    whole = s.groupby(keys)["톤"].sum()
    est_cf = backlog_by_customer(T, origin)
    names = list(part.index.names)
    implied, covered = {}, {}
    for idx, v in part.items():
        rec = dict(zip(names, idx if isinstance(idx, tuple) else (idx,)))
        cf_key = (rec["거래처코드"], rec["제품군"])
        if cf_key not in est_cf or by_cf[cf_key] <= 0:
            continue
        key = tuple(rec[k] for k in keys)
        implied[key] = implied.get(key, 0.0) + est_cf[cf_key] * (v / by_cf[cf_key])
        covered[key] = covered.get(key, 0.0) + v
    out = {}
    for key, ser in implied.items():
        tot = whole.get(key if len(key) > 1 else key[0], 0.0)
        cov = covered[key] / tot if tot else 0.0
        ser = ser.dropna()
        if cov < 0.9 or (origin + 1) not in ser.index:
            continue
        ser = ser.sort_index() / cov
        out[key] = (float(ser[origin + 1]), ser[ser.index <= origin])
    return out


# ------------------------------------------------------------------ 한 번의 예측
def _core(agg: pd.DataFrame, T: Tables, origin, keys, horizons, plan: PlanSignal | None) -> pd.DataFrame:
    hz = [origin + h for h in horizons]
    months = pd.period_range(agg["월"].min(), origin, freq="M")
    ser = agg.set_index(keys + ["월"])["톤"]
    gi = keys.index("제품군") if "제품군" in keys else None
    ui = keys.index("예측단위") if "예측단위" in keys else None
    notices = T.price_notice
    out = []
    for key in sorted({k[:-1] for k in ser.index}):
        y = ser[key].reindex(months, fill_value=0.0)
        r3 = float(y.tail(3).mean())
        ly = [float(y[t - 12]) if (t - 12) in y.index and y[t - 12] > 0 else r3 for t in hz]
        sp = seasonal_forecast(y, origin, horizons)
        base_f = np.array([sp[t] for t in hz])
        m_ev, sd_ev = base_f.copy(), 0.25
        ev = ev_f = None
        if notices is not None and gi is not None:
            ng = notices[notices["제품군"] == key[gi]]
            sidx = seas_idx(y)
            lvl = y.rolling(6, min_periods=3).mean().shift(1)
            adj = np.array([np.mean([sidx[(p - k).month] for k in range(1, 7)]) for p in y.index])
            base_hist = lvl.values / adj * np.array([sidx[p.month] for p in y.index])
            ev = np.array([event_features(ng, m, origin) for m in months])
            ev_f = np.array([event_features(ng, m, origin) for m in hz])
            res = fit_log_linear(y.values, base_hist, [ev[:, 0], ev[:, 1]], base_f, [ev_f[:, 0], ev_f[:, 1]])
            if res:
                m_ev, sd_ev = res
        m_pl = m_ev.copy()
        if plan is not None and ui is not None and gi is not None and key[ui] in plan.units:
            u, f = key[ui], key[gi]
            dec = np.array([1.0 if m.month == 12 else 0.0 for m in months])
            jan = np.array([1.0 if m.month == 1 else 0.0 for m in months])
            z, zf = (ev, ev_f) if ev is not None else (np.zeros((len(months), 2)), np.zeros((len(hz), 2)))
            for k, t in enumerate(hz):
                h = horizons[k]
                xf = plan.implied(u, f, t, origin)
                if xf is None:
                    continue
                xh = np.array([plan.implied(u, f, m, m - h) or np.nan for m in months])
                r2 = fit_log_linear(y.values, xh, [z[:, 0], z[:, 1], dec, jan], [xf],
                                    [[zf[k, 0]], [zf[k, 1]], [1.0 if t.month == 12 else 0.0], [1.0 if t.month == 1 else 0.0]],
                                    min_n=15, fixed_slope=True)
                if r2:
                    m_pl[k], _ = _blend(r2[0][0], r2[1], m_ev[k], sd_ev)
        for k, t in enumerate(hz):
            out.append({**dict(zip(keys, key)), "대상월": t, "차수": horizons[k], "전년동월": ly[k], "최근3개월평균": r3,
                        "계절지수": float(base_f[k]), "+가격공지": float(m_ev[k]), "+생산계획": float(m_pl[k]), "_sd": sd_ev})
    return pd.DataFrame(out)


def forecast_ladder(T: Tables, origin, keys=("예측단위", "제품군"), horizons=(1, 2, 3)) -> pd.DataFrame:
    """원점에서 horizons개월 앞을 사다리 단계별로 예측한다. '예측' 열이 최종값이다."""
    origin, keys, horizons = P(origin), list(keys), list(horizons)
    agg = aggregate(T.sales, keys, origin)
    plan = PlanSignal(T, origin) if T.has("plan", "prod_actual", "spec") else None
    r = _core(agg, T, origin, keys, horizons, plan)
    r["+공급보정"] = r["+생산계획"]
    sd = r["_sd"].values
    if T.has("supply_issue") and "제품군" in keys:
        adj, carry = adjust_supply(agg, T.supply_issue, origin, keys)
        r2 = _core(adj, T, origin, keys, horizons, plan).set_index(keys + ["대상월"])
        idx = pd.MultiIndex.from_frame(r[keys + ["대상월"]])
        r["+공급보정"] = r2["+생산계획"].reindex(idx).values
        sd = r2["_sd"].reindex(idx).values
        for key, moved in carry.items():  # 원점 달에 밀린 물량은 다음 달에 나간다
            mask = (r["대상월"] == origin + 1) & np.logical_and.reduce([r[k] == v for k, v in zip(keys, key)])
            r.loc[mask, "+공급보정"] += moved
    r["+수주잔량"] = r["+공급보정"]
    if T.has("backlog") and "제품군" in keys and "거래처코드" in T.sales.columns and 1 in horizons:
        actual = agg.set_index(keys + ["월"])["톤"]
        pos = {tuple(row): i for i, row in enumerate(r[keys + ["대상월"]].itertuples(index=False, name=None))}
        for key, (est, hist) in backlog_signal(T, origin, keys).items():
            sd_b = log_rmse([actual.get(key + (t,), np.nan) for t in hist.index], hist.values)
            i = pos.get(key + (origin + 1,))
            if sd_b is None or i is None:
                continue
            r.loc[r.index[i], "+수주잔량"], _ = _blend(est, sd_b, r["+공급보정"].iloc[i], float(sd[i]))
    r[FINAL] = r["+수주잔량"]
    return r.drop(columns=["_sd"])


def steps_available(T: Tables, keys) -> dict:
    """어떤 단계가 실제로 자료를 쓰는지 알려 준다(없는 자료는 앞 단계를 물려받음)."""
    fam = "제품군" in keys
    return {"+가격공지": bool(T.has("price_notice") and fam),
            "+생산계획": bool(T.has("plan", "prod_actual", "spec") and fam and "예측단위" in keys),
            "+공급보정": bool(T.has("supply_issue") and fam),
            "+수주잔량": bool(T.has("backlog") and fam and "거래처코드" in T.sales.columns)}

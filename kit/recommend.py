# -*- coding: utf-8 -*-
"""권고 계산 도구: 예측 분포(P10·P50·P90) → 안전재고 → 생산 권고 → 원료 구매 권고.

과제 해결방안의 3단계(실수요 → 순주문 예측 → 제약을 반영한 실행 권고) 중 마지막 단계다.
LLM은 이 결과를 설명만 한다. 숫자는 모두 여기서 나온다.

- 단위: 제품군 × 대상월(생산·구매는 거래처가 아니라 제품군 단위로 정한다).
- 수요 분포: 행마다 σ ≈ (P90 − P10) ÷ 2.563(정규 근사), 제품군 합계는 행끼리 독립으로 보고 √Σσ²(보수적이지 않을 수 있음 → 한계로 표시).
- 안전재고: z(서비스 수준) × 리드타임 기간 수요의 σ.
- 생산 권고: 월초 재고 + 생산 ≥ 그달 P50 + 안전재고가 되게, 배치 단위로 올림.
- 현행 계획: 영업 FCST 합계(판매목표가 곧 계획이 되는 관행, 없으면 전년동월)를 수요로 보고 같은 규칙으로 계산한 생산량.
  그래야 '권고 − 현행'에 재고 효과가 섞이지 않고 수요 예측 차이만 남는다.
- 원료: 생산 × 원단위(BOM) ÷ 수율. 원단위·수율·재고는 가정값이며 결과에 그대로 드러낸다.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from statistics import NormalDist

import numpy as np
import pandas as pd

Z80 = 2 * NormalDist().inv_cdf(0.9)  # P10~P90 폭 = 2.563σ

# 원료 원단위(톤/톤) — 공개 일반값 수준의 가정. 본선에서는 BOM 자료로 바꾼다.
DEFAULT_BOM = {
    "ABS": {"SM": 0.55, "AN": 0.25, "BD": 0.20},
    "PC": {"BPA": 0.89},
    "컴파운드": {"기초수지": 0.85, "첨가제·필러": 0.15},
}


@dataclass
class Assumptions:
    service_level: float = 0.95      # 결품 없이 버틸 확률
    lead_time: int = 1               # 생산 리드타임(개월): 안전재고를 몇 달 치 불확실성으로 잡을지
    batch_t: float = 50.0            # 생산 배치(톤) — 권고량을 이 단위로 올림
    opening_cover: float = 0.5       # 월초 재고 = 직전 3개월 평균 판매 × 이 값(재고 자료가 없을 때의 가정)
    opening_t: dict = field(default_factory=dict)   # 제품군별 월초 재고(톤)를 알면 직접 넣는다
    yield_: float = 0.98             # 수율
    alert_pct: float = 10.0          # 현행 계획 대비 이만큼(%) 벗어나면 편차 알림
    bom: dict = field(default_factory=lambda: {k: dict(v) for k, v in DEFAULT_BOM.items()})

    def notes(self) -> list[str]:
        return [f"서비스 수준 {self.service_level:.0%}(z={NormalDist().inv_cdf(self.service_level):.2f}), 리드타임 {self.lead_time}개월",
                f"생산 배치 {self.batch_t:g}톤 단위로 올림, 수율 {self.yield_:.0%}",
                "월초 재고: " + (", ".join(f"{k} {v:,.0f}톤" for k, v in self.opening_t.items()) if self.opening_t
                                 else f"재고 자료가 없어 직전 3개월 평균 판매의 {self.opening_cover:g}개월분으로 가정"),
                "원료 원단위(톤/톤): " + "; ".join(f"{k} " + ", ".join(f"{m} {u:g}" for m, u in v.items()) for k, v in self.bom.items()),
                "현행 계획 = 영업 FCST 합계(없으면 전년동월 실적)를 수요로 보고 같은 재고·안전재고 규칙으로 계산한 생산량",
                "제품군 합계의 수요 불확실성은 거래처끼리 독립이라고 보고 합쳤어요(같이 움직이면 실제보다 좁아요)"]


def _family_month(fc: pd.DataFrame) -> pd.DataFrame:
    d = fc.copy()
    d["대상월"] = d["대상월"].map(str)
    d["_var"] = ((d["P90"] - d["P10"]) / Z80) ** 2
    g = d.groupby(["제품군", "대상월"], as_index=False).agg(P50=("P50", "sum"), _var=("_var", "sum"),
                                                          전년동월=("전년동월", "sum"), 차수=("차수", "min"))
    g["σ"] = np.sqrt(g["_var"])
    return g.drop(columns="_var")


def _current_plan(T, fc: pd.DataFrame, origin) -> pd.DataFrame:
    """현행 계획: 원점까지 작성된 가장 최신 영업 FCST를 제품군 × 대상월로 합친다."""
    if T is not None and T.has("fcst"):
        f = T.fcst.copy()
        f = f[f["작성월"] <= origin]
        # 키마다 가장 최신 작성월을 고르고, 그 작성월의 행은 모두 더한다(그레이드 단위처럼 한 키에 여러 행이어도 버리지 않게)
        latest = f.groupby(["거래처코드", "제품군", "대상월"])["작성월"].transform("max")
        f = f[f["작성월"] == latest]
        # 값이 모두 비어 있으면 0이 아니라 빈 값으로 남겨, 아래에서 '전년동월 대신'으로 표시되게 한다
        p = (f.groupby(["제품군", "대상월"])["FCST_톤"].sum(min_count=1).reset_index().rename(columns={"FCST_톤": "현행계획"}))
        p["대상월"] = p["대상월"].map(str)
        p["현행계획_출처"] = "영업 FCST"
        return p
    return pd.DataFrame(columns=["제품군", "대상월", "현행계획", "현행계획_출처"])


def _opening(T, origin, family: str, a: Assumptions) -> tuple[float, str]:
    if family in a.opening_t:
        return float(a.opening_t[family]), "입력값"
    if T is not None and T.has("sales"):
        s = T.sales[(T.sales["제품군"] == family) & (T.sales["월"] <= origin) & (T.sales["월"] > origin - 3)]
        avg = float(s.groupby("월")["톤"].sum().mean()) if len(s) else 0.0
        return avg * a.opening_cover, f"직전 3개월 평균 {avg:,.0f}톤 × {a.opening_cover:g}개월(가정)"
    return 0.0, "재고 정보 없음(0으로 가정)"


def _drivers(fc: pd.DataFrame, family: str, month: str) -> list[dict]:
    """그 달 제품군 합계에서 신호별 기여(톤) — 사다리 단계 차이를 합친 값."""
    steps = [c for c in ("계절지수", "+가격공지", "+생산계획", "+공급보정", "+수주잔량") if c in fc.columns]
    d = fc[(fc["제품군"] == family) & (fc["대상월"].map(str) == month)]
    if not len(d) or len(steps) < 2:
        return []
    out = [{"요인": "계절지수(출발점)", "톤": round(float(d[steps[0]].sum()), 1)}]
    for a, b in zip(steps, steps[1:]):
        out.append({"요인": b.lstrip("+"), "톤": round(float((d[b] - d[a]).sum()), 1)})
    ev = sorted({e for e in d.get("사건", pd.Series(dtype=str)).fillna("") if e})
    if ev:
        out.append({"요인": "걸린 사건", "톤": None, "내용": " / ".join(ev)})
    return out


def recommend(fc: pd.DataFrame, T=None, origin=None, family: str | None = None, a: Assumptions | None = None) -> dict:
    """제품군별 월 생산·원료 구매 권고. 반환: {'가정', '권고'(행 목록), '원료', '알림', '요인'}."""
    a = a or Assumptions()
    bad = []
    if not 0.5 <= float(a.service_level) < 1:
        bad.append("서비스 수준은 50% 이상 100% 미만이어야 해요")
    if not float(a.batch_t) > 0:
        bad.append("생산 배치는 0보다 커야 해요")
    if not 0 < float(a.yield_) <= 1:
        bad.append("수율은 0 초과 1 이하여야 해요")
    if int(a.lead_time) < 1:
        bad.append("리드타임은 1개월 이상이어야 해요")
    if any(float(v) < 0 for v in a.opening_t.values()):
        bad.append("월초 재고는 음수일 수 없어요")
    if bad:
        return {"error": "입력값 확인: " + "; ".join(bad)}
    z = NormalDist().inv_cdf(a.service_level)
    g = _family_month(fc)
    if family:
        g = g[g["제품군"] == family]
    if not len(g):
        return {"error": f"'{family}' 제품군 예측이 없습니다."}
    origin = origin if origin is not None else pd.Period(min(g["대상월"]), "M") - 1
    g = g.merge(_current_plan(T, fc, origin), on=["제품군", "대상월"], how="left")
    # 영업 FCST가 빠진 제품군·월만 전년동월로 채우고, 섞였다는 사실을 가정과 알림에 드러낸다
    g.loc[g["현행계획"].isna(), "현행계획_출처"] = "전년동월(영업 FCST 없음)"
    g["현행계획"] = g["현행계획"].fillna(g["전년동월"])
    mixed = g[g["현행계획_출처"] != "영업 FCST"]

    rows, mats, alerts, drivers = [], [], [], {}
    def _prod(demand, ss, inv):
        need = demand + ss - inv
        return 0.0 if need <= 0 else math.ceil(need / a.batch_t) * a.batch_t

    for fam, gf in g.sort_values("대상월").groupby("제품군"):
        inv, src = _opening(T, origin, fam, a)
        inv_cur = inv
        sig = gf["σ"].to_numpy()
        for i, r in enumerate(gf.itertuples(index=False)):
            win = sig[i:i + a.lead_time]
            ss = z * math.sqrt(float((win ** 2).sum()))
            prod = _prod(r.P50, ss, inv)
            close = inv + prod - r.P50
            plan_d = float(r.현행계획)
            prod_cur = _prod(plan_d, ss, inv_cur)  # 현행 수요(영업 FCST)로 같은 규칙을 돌린 생산량
            inv_cur = inv_cur + prod_cur - plan_d
            dev = (r.P50 / plan_d - 1) * 100 if plan_d else float("nan")
            row = {"제품군": fam, "대상월": r.대상월, "차수": int(r.차수), "수요P50": round(r.P50, 1),
                   "수요σ": round(float(r.σ), 1), "안전재고": round(ss, 1), "월초재고": round(inv, 1),
                   "권고생산": round(prod, 1), "월말재고(예상)": round(close, 1),
                   "현행수요": round(plan_d, 1), "현행계획_출처": r.현행계획_출처, "현행생산": round(prod_cur, 1),
                   "생산조정(권고−현행)": round(prod - prod_cur, 1),
                   "수요편차(%)": round(dev, 1) if not math.isnan(dev) else None}
            if i == 0:
                row["월초재고_근거"] = src
            rows.append(row)
            if not math.isnan(dev) and abs(dev) >= a.alert_pct:
                alerts.append({"제품군": fam, "대상월": r.대상월, "수요편차(%)": round(dev, 1),
                               "생산조정(권고−현행)": row["생산조정(권고−현행)"], "현행계획_출처": r.현행계획_출처})
            for m, u in a.bom.get(fam, {}).items():
                mats.append({"제품군": fam, "대상월": r.대상월, "원료": m,
                             "권고소요": round(prod * u / a.yield_, 1),
                             "현행소요": round(prod_cur * u / a.yield_, 1),
                             "구매조정(권고−현행)": round((prod - prod_cur) * u / a.yield_, 1)})
            drivers[f"{fam} {r.대상월}"] = _drivers(fc, fam, r.대상월)
            inv = close
    notes = a.notes()
    if len(mixed) and (g["현행계획_출처"] == "영업 FCST").any():
        notes.append("주의: 영업 FCST가 없는 " + ", ".join(f"{x.제품군} {x.대상월}" for x in mixed.itertuples())
                     + "은 현행 계획을 전년동월로 대신했어요(출처가 섞임)")
    return {"가정": notes, "권고": rows, "원료": mats, "알림": alerts, "요인": drivers,
            "읽는 법": "권고생산 = 그달 수요P50 + 안전재고 − 월초재고(배치 단위 올림). 현행생산은 같은 규칙에 영업 FCST를 넣은 값이라 "
                     "생산조정(권고−현행)은 수요 예측 차이에서만 나온다. "
                     "숫자는 가정에 따른 계산이며, 담당자 승인 전에는 계획에 반영하지 않는다."}


def validate(r: dict, fc: pd.DataFrame, a: Assumptions, origin=None) -> list[str]:
    """승인 전 검증 규칙(해결방안: 단위·기간·버전·계층 합계). 문제가 있으면 문장 목록, 없으면 빈 목록 → 승인 차단에 쓴다."""
    bad = []
    rows = pd.DataFrame(r.get("권고", []))
    if not len(rows):
        return ["권고 결과가 비어 있어요."]
    if (rows[["권고생산", "안전재고", "수요P50"]] < 0).any().any():
        bad.append("음수인 생산·안전재고·수요가 있어요.")
    if ((rows["권고생산"] / a.batch_t) % 1 > 1e-9).any():
        bad.append(f"권고생산이 배치({a.batch_t:g}톤) 단위가 아니에요.")
    g = fc.assign(대상월=fc["대상월"].map(str)).groupby(["제품군", "대상월"])["P50"].sum()
    for x in rows.itertuples(index=False):  # 계층 합계: 제품군 수요 = 예측단위 P50의 합
        if abs(g.get((x.제품군, x.대상월), float("nan")) - x.수요P50) > 0.5:
            bad.append(f"{x.제품군} {x.대상월}: 수요 합계가 예측표 합계와 달라요.")
    if origin is not None:  # 기간: 대상월은 원점 다음 달부터
        early = rows[rows["대상월"].map(lambda m: pd.Period(m, "M") <= origin)]
        if len(early):
            bad.append(f"원점({origin}) 이전 달이 권고에 들어 있어요: {sorted(set(early['대상월']))}")
    big = rows[rows["권고생산"] > 3 * rows["수요P50"].clip(lower=1)]
    if len(big):
        bad.append("권고생산이 수요의 3배를 넘는 달이 있어요(단위·재고 입력 확인).")
    return bad


def assumptions_from(**kw) -> Assumptions:
    a = Assumptions()
    for k, v in kw.items():
        if v is None:
            continue
        key = "yield_" if k == "yield" else k
        if hasattr(a, key):
            setattr(a, key, v)
    return a


__all__ = ["Assumptions", "recommend", "validate", "assumptions_from", "DEFAULT_BOM", "asdict"]

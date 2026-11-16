#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""미래 정보 누출 시험: 원점 '뒤'의 자료를 마구 흔들어도 원점의 예측이 그대로인지 본다.

  음성 대조: 원점 뒤 자료(판매·수주잔량·계획·생산실적·공지·공급 이슈·FCST·지표)를 바꾼다 → 예측이 바뀌면 누출
  양성 대조: 원점 달의 판매를 바꾼다 → 예측이 바뀌어야 정상(시험이 모형까지 닿는지 확인)

    scripts/py scripts/leak_test.py                       # 원점 3곳(마지막−1, −6, −12)
    scripts/py scripts/leak_test.py --origins 2026-03,2025-10 --keys 거래처코드,제품군
"""
import argparse
import sys

import numpy as np
import pandas as pd

from _common import add_source_args, load
from kit.core import P, Tables
from kit.models import FINAL, STEPS, forecast_ladder

TIME_COL = {"sales": "월", "backlog": "기준월", "plan": "작성월", "prod_actual": "월", "price_notice": "공지월",
            "supply_issue": "발생월", "fcst": "작성월", "indicators": "발표월", "memo": "월", "spec": "등록월"}
VALUE_COL = {"sales": "톤", "backlog": "수주잔량_톤", "plan": "계획수량", "prod_actual": "생산실적", "price_notice": "변동률",
             "supply_issue": "출하가능비율", "fcst": "FCST_톤", "indicators": "값", "spec": "점유율"}


def perturb(T: Tables, origin, rng, mode="future") -> tuple[Tables, list]:
    """mode='future': 원점 뒤 행을 흔든다 / 'origin': 원점 달 판매만 흔든다."""
    T2, touched = Tables(T), []
    for name, tcol in TIME_COL.items():
        df = T.get(name)
        if not isinstance(df, pd.DataFrame) or tcol not in df.columns or name not in VALUE_COL:
            continue
        if mode == "origin" and name != "sales":
            continue
        d = df.copy()
        mask = (d[tcol] > origin) if mode == "future" else (d[tcol] == origin)
        mask = mask.fillna(False).astype(bool)
        if not mask.any():
            continue
        v = VALUE_COL[name]
        d.loc[mask, v] = d.loc[mask, v].astype(float) * rng.uniform(0.3, 2.5, int(mask.sum()))
        if mode == "future" and name == "price_notice":  # 원점 뒤 공지를 하나 더 만든다
            extra = d[mask].head(1).copy()
            if len(extra):
                extra["적용월"] = origin + 1
                d = pd.concat([d, extra], ignore_index=True)
        T2[name] = d
        touched.append(f"{name}({int(mask.sum())}행)")
    return T2, touched


def compare(a: pd.DataFrame, b: pd.DataFrame, keys) -> pd.Series:
    cols = [c for c in STEPS + [FINAL] if c in a.columns]
    j = a.merge(b, on=list(keys) + ["대상월"], suffixes=("", "_2"), how="outer")
    return pd.Series({c: float(np.nanmax(np.abs(j[c].fillna(-1) - j[c + "_2"].fillna(-1)))) for c in cols})


def main():
    ap = argparse.ArgumentParser(description="미래 정보 누출 시험")
    add_source_args(ap)
    ap.add_argument("--origins", default=None, help="쉼표로 구분한 원점들(기본: 마지막−1, −6, −12)")
    ap.add_argument("--keys", default="예측단위,제품군")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    T = load(a)
    keys = a.keys.split(",")
    last = T.sales["월"].max()
    origins = [P(o) for o in a.origins.split(",")] if a.origins else [last - 1, last - 6, last - 12]
    rng = np.random.default_rng(a.seed)
    bad = 0
    rows = []
    for o in origins:
        base = forecast_ladder(T, o, keys)
        T_future, touched = perturb(T, o, rng, "future")
        neg = compare(base, forecast_ladder(T_future, o, keys), keys)
        T_origin, _ = perturb(T, o, rng, "origin")
        pos = compare(base, forecast_ladder(T_origin, o, keys), keys)
        leak = neg[neg > 1e-6]
        bad += len(leak)
        rows.append({"원점": str(o), "흔든 자료": ", ".join(touched) or "(원점 뒤 자료 없음)",
                     "음성 대조(최대 변화, 톤)": f"{neg.max():.6f}", "누출 단계": ", ".join(leak.index) or "없음",
                     "양성 대조(원점 달 변경 시 최대 변화, 톤)": f"{pos.max():,.1f}"})
        if pos.max() < 1e-6:
            print(f"주의: 원점 {o}에서 양성 대조가 예측을 바꾸지 못했어요(시험이 모형에 닿지 않음).")
    out = pd.DataFrame(rows)
    pd.set_option("display.width", 200)
    print(out.to_string(index=False))
    spec = T.get("spec")
    if isinstance(spec, pd.DataFrame) and len(spec) and "등록월" not in spec.columns:
        print("\n참고: spec에 등록월 열이 없어 스펙 변경 시점은 시험하지 못했어요(최신 스펙이 과거 원점에도 보임).")
    print("\n결과:", "누출 없음 ✓" if bad == 0 else f"누출 의심 {bad}건 ✗ — 위 '누출 단계'의 코드를 확인하세요.")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()

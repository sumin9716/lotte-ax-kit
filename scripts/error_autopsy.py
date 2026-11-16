#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""오차 부검: 과거 검증(outputs/backtest.csv)에서 오차가 어디서 많이 나는지 묶음별로 쪼갠다.

    scripts/py scripts/error_autopsy.py [--step 예측] [--top 10]
결과: outputs/error_autopsy.md — 오차 기여 상위 묶음, 사건 달 vs 평소 달, 월별 편향, 단계별 득실, 최악의 행
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from _common import ROOT, meta
from kit.core import md_table
from kit.models import FINAL, STEPS


def table(bt, by, pred, act="실적"):
    g = bt.assign(_e=(bt[pred] - bt[act]).abs(), _s=bt[pred] - bt[act]).groupby(by)
    t = pd.DataFrame({"오차합(톤)": g["_e"].sum(), "실적합(톤)": g[act].sum(), "편향합(톤)": g["_s"].sum(), "행": g.size()})
    t["WAPE%"] = t["오차합(톤)"] / t["실적합(톤)"].replace(0, np.nan) * 100
    t["Bias%"] = t["편향합(톤)"] / t["실적합(톤)"].replace(0, np.nan) * 100
    t["오차 기여%"] = t["오차합(톤)"] / t["오차합(톤)"].sum() * 100
    return t.sort_values("오차합(톤)", ascending=False)


def main():
    ap = argparse.ArgumentParser(description="오차 부검")
    ap.add_argument("--out", default=str(ROOT / "outputs"))
    ap.add_argument("--step", default=FINAL, help="볼 단계 열(기본: 예측)")
    ap.add_argument("--top", type=int, default=10)
    a = ap.parse_args()
    out = Path(a.out)
    bt = pd.read_csv(out / "backtest.csv", encoding="utf-8-sig")
    keys = meta(out).get("단위", ["예측단위", "제품군"])
    p = a.step
    bt["대상월_월"] = bt["대상월"].str[5:7]
    bt["사건여부"] = np.where(bt.get("사건", pd.Series("", index=bt.index)).fillna("").ne(""), "사건 있음", "평소")
    lines = [f"# 오차 부검 ({p}, 과거 검증 {bt['원점'].nunique()}개 원점, {len(bt)}행)", "",
             f"전체 WAPE {(bt[p] - bt['실적']).abs().sum() / bt['실적'].sum() * 100:.1f}%, "
             f"Bias {(bt[p] - bt['실적']).sum() / bt['실적'].sum() * 100:+.1f}%", ""]
    for title, by in ((f"{' × '.join(keys)}별 오차 기여 상위 {a.top}", keys), ("차수별", "차수"),
                      ("사건 달 vs 평소 달", "사건여부"), ("대상월의 달(1~12월)별 — 계절 편향 확인", "대상월_월")):
        t = table(bt, by, p)
        t = t.head(a.top) if isinstance(by, list) else t.sort_index()
        lines += [f"## {title}", "", md_table(t.reset_index()), ""]
    if "사건" in bt.columns:
        ev = bt[bt["사건"].fillna("") != ""].assign(사건1=lambda d: d["사건"].str.split(", ").str[0].str.replace(r"\(.*\)", "", regex=True))
        if len(ev):
            lines += ["## 사건 종류별", "", md_table(table(ev, "사건1", p).reset_index()), ""]
    steps = [s for s in STEPS if s in bt.columns and s not in ("전년동월", "최근3개월평균")]
    rows = []
    for prev, cur in zip(steps[:-1], steps[1:]):
        g = table(bt, keys, cur)["오차합(톤)"] - table(bt, keys, prev)["오차합(톤)"]
        rows.append({"단계": cur, "전체 오차 변화(톤)": g.sum(), "좋아진 묶음": int((g < -1e-6).sum()), "나빠진 묶음": int((g > 1e-6).sum()),
                     "가장 나빠진 곳": ", ".join(map(str, g.idxmax())) if g.max() > 1e-6 else "-", "그곳 변화(톤)": g.max()})
    lines += ["## 단계별 득실(앞 단계 대비 오차합 변화, 음수가 개선)", "", md_table(pd.DataFrame(rows)), ""]
    worst = bt.assign(오차=(bt[p] - bt["실적"]), 절대오차=(bt[p] - bt["실적"]).abs()).sort_values("절대오차", ascending=False).head(a.top)
    cols = ["원점", "대상월", "차수"] + keys + [p, "실적", "오차"] + (["사건"] if "사건" in bt.columns else [])
    lines += [f"## 가장 크게 틀린 행 {a.top}개", "", md_table(worst[cols].fillna("")), "",
              "읽는 법: 오차 기여가 큰 묶음부터, 사건 달에 몰리는지(사건 처리 부족)·특정 달에 몰리는지(계절·재고 조정)·"
              "특정 단계에서 나빠졌는지(신호의 부작용)를 본다. 가설마다 자료 근거를 찾은 뒤 /add-signal 로 한 단계씩 시험한다.", ""]
    (out / "error_autopsy.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines)[:5000])
    print(f"\n저장: {out / 'error_autopsy.md'}")


if __name__ == "__main__":
    main()

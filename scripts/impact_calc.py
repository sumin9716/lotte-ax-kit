#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""비즈니스 임팩트 추정: 예측 오차가 줄면 안전재고·운전자본이 얼마나 줄어드는지(가정을 드러낸 계산).

    scripts/py scripts/impact_calc.py [--base 전년동월] [--new 예측] [--lead 1] [--z 1.65] [--hold 0.15]
                                       [--price 2800000 | --amount-unit 1000000]
계산: 계열마다 안전재고 = z × (차수=리드타임인 예측의 과거 RMSE). 기준 방식과 새 방식의 차이 × 톤당 가격 = 운전자본 차이,
      × 연간 재고 유지비율 = 연간 비용 차이. 모든 숫자는 '가정에 따른 추정'으로만 말한다.
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from _common import ROOT, load_tables, meta, normal_sales  # noqa: F401


def main():
    ap = argparse.ArgumentParser(description="비즈니스 임팩트 추정")
    ap.add_argument("--out", default=str(ROOT / "outputs"))
    ap.add_argument("--base", default="전년동월", help="비교 기준 방식(사다리 단계 이름)")
    ap.add_argument("--new", default="예측", help="새 방식")
    ap.add_argument("--lead", type=int, default=1, help="보충 리드타임(개월) = 쓸 예측 차수")
    ap.add_argument("--z", type=float, default=1.65, help="서비스 수준 계수(1.65 ≈ 결품 없이 95% 달)")
    ap.add_argument("--hold", type=float, default=0.15, help="연간 재고 유지비율(자금·보관·진부화), 가정")
    ap.add_argument("--price", type=float, default=None, help="톤당 가격(원). 없으면 판매 금액÷톤으로 추정")
    ap.add_argument("--amount-unit", type=float, default=1e6, help="sales.금액 단위(원). 백만원이면 1000000")
    a = ap.parse_args()
    out = Path(a.out)
    bt = pd.read_csv(out / "backtest.csv", encoding="utf-8-sig")
    keys = meta(out).get("단위", ["예측단위", "제품군"])
    d = bt[bt["차수"] == a.lead]
    if not len(d):
        raise SystemExit(f"차수 {a.lead}인 과거 검증 행이 없어요.")
    rmse = lambda col: d.assign(_e2=(d[col] - d["실적"]) ** 2).groupby(keys)["_e2"].mean() ** 0.5  # noqa: E731
    ss_b, ss_n = a.z * rmse(a.base), a.z * rmse(a.new)
    price, src = a.price, "입력값"
    if price is None:
        T = load_tables(out / "store.sqlite")
        s = normal_sales(T)
        if "금액" in s.columns:
            r = s[s["월"] > s["월"].max() - 12]
            price, src = float(r["금액"].sum() * a.amount_unit / r["톤"].sum()), f"최근 12개월 판매 금액÷물량(금액 단위 {a.amount_unit:,.0f}원)"
    tb, tn = ss_b.sum(), ss_n.sum()
    lines = [f"# 비즈니스 임팩트 추정 — {a.base} 방식 → {a.new}", "",
             "**가정에 따른 추정입니다.** 실제 재고 정책·리드타임·가격으로 바꿔 다시 계산하세요.", "",
             "| 항목 | 값 |", "| --- | --- |",
             f"| 비교 | {a.base} → {a.new} (M+{a.lead} 예측의 과거 RMSE, 원점 {bt['원점'].nunique()}개) |",
             f"| 안전재고(톤) | {tb:,.0f} → {tn:,.0f} ({tn - tb:+,.0f}, {tn / tb - 1:+.0%}) |"]
    if price:
        wc = (tb - tn) * price
        lines += [f"| 톤당 가격 | {price:,.0f}원 ({src}) |",
                  f"| 운전자본 감소 | {wc / 1e8:,.1f}억 원 |",
                  f"| 연간 유지비 감소 | {wc * a.hold / 1e8:,.1f}억 원 (유지비율 {a.hold:.0%} 가정) |"]
    lines += [f"| 서비스 수준 계수 z | {a.z} |", "",
              "계산식: 안전재고 = z × RMSE(계열별 M+리드타임 예측 오차), 운전자본 = 안전재고 감소 × 톤당 가격, 연간 비용 = 운전자본 × 유지비율.",
              "한계: 계열 간 상관, 실제 재고 정책(주문 주기·최소 주문량), 결품 비용은 반영하지 않았습니다.", "",
              "## 계열별 안전재고 변화 상위 10(톤)", "",
              _table(pd.DataFrame({"기준": ss_b, "새 방식": ss_n, "변화": ss_n - ss_b}).sort_values("변화").head(10).reset_index())]
    (out / "impact.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print(f"\n저장: {out / 'impact.md'}")


def _table(df):
    from kit.core import md_table
    return md_table(df)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""발표용 그림(PNG) 만들기: outputs/의 결과로 슬라이드에 바로 넣을 그림을 같은 스타일로 그린다.

    scripts/py scripts/make_figures.py            → outputs/figures/*.png
  01_ladder.png       신호를 더할 때의 과거 검증 오차(사다리)
  02_total.png        전체 실적과 예측(P10~P90)
  03_by_unit.png      예측 단위별 오차: 전년동월 방식 vs 최종
  04_fcst_bias.png    담당자별 FCST 편향(M+1) — 영업 FCST 자료가 있을 때
"""
import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib import font_manager  # noqa: E402

from _common import ROOT, load_tables, meta, normal_sales  # noqa: E402

INK, INK2, MUTED, GRID, BASE = "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7"
BLUE, ORANGE, SURFACE = "#2a78d6", "#eb6834", "#fcfcfb"
FONTS = ["AppleGothic", "Apple SD Gothic Neo", "Malgun Gothic", "NanumGothic", "Noto Sans CJK KR", "Noto Sans KR"]


def setup():
    have = {f.name for f in font_manager.fontManager.ttflist}
    font = next((f for f in FONTS if f in have), None)
    plt.rcParams.update({"font.family": font or "sans-serif", "axes.unicode_minus": False, "figure.facecolor": SURFACE,
                         "axes.facecolor": SURFACE, "axes.edgecolor": BASE, "axes.labelcolor": INK2, "xtick.color": MUTED,
                         "ytick.color": MUTED, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
                         "axes.spines.top": False, "axes.spines.right": False, "font.size": 11, "savefig.dpi": 200})
    return font


def ladder(out, figs):
    lad = pd.read_csv(out / "ladder.csv", encoding="utf-8-sig")
    fig, ax = plt.subplots(figsize=(8, 4.5))
    colors = [BASE if s in ("전년동월", "최근3개월평균") else BLUE for s in lad["단계"]]
    ax.barh(lad["단계"][::-1], lad["WAPE"][::-1], color=colors[::-1], height=0.55)
    for i, (s, v) in enumerate(zip(lad["단계"][::-1], lad["WAPE"][::-1])):
        ax.text(v + 0.1, i, f"{v:.1f}%", va="center", color=INK2, fontsize=10)
    ax.set_xlabel("과거 검증 오차 WAPE(%) — 낮을수록 좋음")
    ax.set_title("신호를 하나씩 더할 때의 예측 오차", loc="left", color=INK, fontsize=13)
    ax.grid(axis="y", visible=False)
    fig.tight_layout()
    fig.savefig(figs / "01_ladder.png")
    plt.close(fig)


def total(out, figs):
    T = load_tables(out / "store.sqlite")
    s = normal_sales(T)
    h = s.groupby("월")["톤"].sum().tail(24)
    fc = pd.read_csv(out / "forecast.csv", encoding="utf-8-sig").groupby("대상월")[["P10", "P50", "P90"]].sum()
    x_h = [p.to_timestamp() for p in h.index]
    x_f = [pd.Period(m, "M").to_timestamp() for m in fc.index]
    fig, ax = plt.subplots(figsize=(8, 4.5))
    ax.plot(x_h, h.values, color=BLUE, lw=2, label="실적")
    ax.fill_between([x_h[-1]] + x_f, [h.values[-1]] + list(fc["P10"]), [h.values[-1]] + list(fc["P90"]), color=ORANGE, alpha=0.18, lw=0, label="P10~P90")
    ax.plot([x_h[-1]] + x_f, [h.values[-1]] + list(fc["P50"]), color=ORANGE, lw=2, ls="--", label="예측(P50)")
    ax.set_title("전체 판매(톤): 실적과 예측", loc="left", color=INK, fontsize=13, pad=26)
    ax.legend(frameon=False, loc="lower left", bbox_to_anchor=(0, 1.0), ncol=3, borderaxespad=0.2)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(figs / "02_total.png")
    plt.close(fig)


def by_unit(out, figs, keys):
    bt = pd.read_csv(out / "backtest.csv", encoding="utf-8-sig")
    u = keys[0]
    g = bt.assign(e0=(bt["전년동월"] - bt["실적"]).abs(), e1=(bt["예측"] - bt["실적"]).abs()).groupby(u)[["e0", "e1", "실적"]].sum()
    g = (g[["e0", "e1"]].div(g["실적"], axis=0) * 100).sort_values("e1")
    fig, ax = plt.subplots(figsize=(8, 4.5))
    y = range(len(g))
    ax.barh([i + 0.2 for i in y], g["e0"], height=0.38, color=BASE, label="전년동월 방식")
    ax.barh([i - 0.2 for i in y], g["e1"], height=0.38, color=BLUE, label="최종 예측")
    ax.set_yticks(list(y), g.index)
    ax.set_xlabel("과거 검증 오차 WAPE(%)")
    ax.set_title(f"{u}별 예측 오차", loc="left", color=INK, fontsize=13)
    ax.legend(frameon=False, loc="lower right")
    ax.grid(axis="y", visible=False)
    fig.tight_layout()
    fig.savefig(figs / "03_by_unit.png")
    plt.close(fig)


def fcst_bias(out, figs):
    p = out / "fcst_diagnosis.csv"
    if not p.exists():
        return False
    d = pd.read_csv(p, encoding="utf-8-sig")
    d = d[d["차수"] == 1].sort_values("Bias%")
    fig, ax = plt.subplots(figsize=(8, 4.5))
    ax.barh(d["담당자"], d["Bias%"], color=BLUE, height=0.55)
    ax.axvline(0, color=INK2, lw=1)
    lo, hi = float(d["Bias%"].min()), float(d["Bias%"].max())
    span = max(hi - lo, 1.0)
    ax.set_xlim(min(lo, 0) - 0.18 * span, max(hi, 0) + 0.18 * span)  # 숫자 라벨이 축 밖으로 나가지 않게
    for i, v in enumerate(d["Bias%"]):
        ax.text(v + (0.3 if v >= 0 else -0.3), i, f"{v:+.1f}%", va="center", ha="left" if v >= 0 else "right", color=INK2, fontsize=10)
    ax.set_xlabel("M+1 FCST 편향(%) — +는 과대, −는 과소")
    ax.set_title("담당자별 영업 FCST 편향", loc="left", color=INK, fontsize=13)
    ax.grid(axis="y", visible=False)
    fig.tight_layout()
    fig.savefig(figs / "04_fcst_bias.png")
    plt.close(fig)
    return True


def main():
    ap = argparse.ArgumentParser(description="발표용 그림")
    ap.add_argument("--out", default=str(ROOT / "outputs"))
    a = ap.parse_args()
    out = Path(a.out)
    figs = out / "figures"
    figs.mkdir(parents=True, exist_ok=True)
    font = setup()
    if not font:
        print("주의: 한글 글꼴을 찾지 못했어요(네모로 보일 수 있음). 맥은 AppleGothic이 기본으로 있어요.")
    keys = meta(out).get("단위", ["예측단위", "제품군"])
    ladder(out, figs)
    total(out, figs)
    by_unit(out, figs, keys)
    made = ["01_ladder.png", "02_total.png", "03_by_unit.png"] + (["04_fcst_bias.png"] if fcst_bias(out, figs) else [])
    print(f"글꼴 {font}, 저장: {figs}/ " + ", ".join(made))


if __name__ == "__main__":
    main()

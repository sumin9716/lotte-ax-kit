#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""제출 파일 점검: 양식과 열·행·키가 같은지, 값이 말이 되는지, 이전 제출과 무엇이 달라졌는지.

    scripts/py scripts/check_submission.py outputs/submission_task1.csv --template data/raw/.../제출양식_과제1.csv [--prev 이전.csv]
오류가 있으면 종료 코드 1. 경고는 확인만 하면 된다.
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from _common import ROOT
from kit.clean import to_period
from kit.io import sniff_csv


def read(p):
    enc, sep = sniff_csv(p)
    return pd.read_csv(p, encoding=enc, sep=sep, dtype=str), enc, sep


def main():
    ap = argparse.ArgumentParser(description="제출 파일 점검")
    ap.add_argument("submission")
    ap.add_argument("--template", required=True)
    ap.add_argument("--prev", default=None, help="이전 제출 파일(달라진 점 비교)")
    ap.add_argument("--max-ratio", type=float, default=3.0, help="같은 키의 전년 동월 실적 대비 이 배수를 넘으면 경고")
    a = ap.parse_args()
    err, warn, info = [], [], []
    sub, enc, sep = read(a.submission)
    tpl, tenc, tsep = read(a.template)
    raw = Path(a.submission).read_bytes()
    info.append(f"인코딩 {enc}(양식 {tenc}), 구분자 {sep!r}, BOM {'있음' if raw.startswith(bytes([0xEF, 0xBB, 0xBF])) else '없음'}, 행 {len(sub)}(양식 {len(tpl)})")
    if enc != tenc:
        warn.append(f"인코딩이 양식과 달라요: {enc} vs {tenc}")
    sub.columns, tpl.columns = [c.strip() for c in sub.columns], [c.strip() for c in tpl.columns]
    if list(sub.columns) != list(tpl.columns):
        err.append(f"열 이름·순서가 양식과 달라요: {list(sub.columns)} vs {list(tpl.columns)}")
    vals = [c for c in tpl.columns if tpl[c].isna().all()]  # 양식에서 비어 있는 열 = 채울 값
    keys = [c for c in tpl.columns if c not in vals]
    if not set(keys) <= set(sub.columns):
        err.append(f"키 열이 없어요: {set(keys) - set(sub.columns)}")
    else:
        norm = lambda d: d[keys].apply(lambda col: col.map(lambda v: str(to_period(v)) if col.name == "대상월" else str(v).strip()))  # noqa: E731
        ks, kt = norm(sub), norm(tpl)
        if "대상월" in keys and (sub["대상월"].str.strip() != tpl["대상월"].reindex(sub.index).astype(str).str.strip()).any() and len(sub) == len(tpl):
            if (ks["대상월"] == kt["대상월"]).all():
                warn.append("대상월 표기가 양식과 달라요(같은 달이지만 글자가 다름). 양식 표기를 그대로 쓰세요.")
        st, tt = set(map(tuple, ks.values)), set(map(tuple, kt.values))
        if tt - st:
            err.append(f"양식에 있는데 빠진 행 {len(tt - st)}개: {sorted(tt - st)[:5]}")
        if st - tt:
            err.append(f"양식에 없는 행 {len(st - tt)}개: {sorted(st - tt)[:5]}")
        if ks.duplicated().any():
            err.append(f"같은 키가 두 번 이상: {int(ks.duplicated().sum())}행")
        if len(sub) == len(tpl) and not (ks.values == kt.values).all() and not (tt - st) and not (st - tt):
            warn.append("행 순서가 양식과 달라요(채점이 순서에 기대면 문제). 양식 순서로 맞추세요.")
    num = {}
    for c in [c for c in vals if c in sub.columns]:
        x = pd.to_numeric(sub[c].astype(str).str.replace(",", ""), errors="coerce")
        num[c] = x
        if x.isna().any():
            err.append(f"{c}: 빈 값·숫자 아님 {int(x.isna().sum())}행")
        if (x < 0).any():
            err.append(f"{c}: 음수 {int((x < 0).sum())}행")
        if x.notna().any():
            info.append(f"{c}: 합계 {x.sum():,.1f}, 최소 {x.min():,.1f}, 최대 {x.max():,.1f}")
    trio = [c for c in ("P10", "P50", "P90") if c in num] or [c for c in ("P10", "보정FCST", "P90") if c in num]
    if len(trio) == 3:
        lo, mid, hi = (num[c] for c in trio)
        if (lo > mid + 1e-9).any() or (mid > hi + 1e-9).any():
            err.append(f"{trio[0]} ≤ {trio[1]} ≤ {trio[2]} 순서가 깨진 행 {int(((lo > mid + 1e-9) | (mid > hi + 1e-9)).sum())}개")
        w = ((hi - lo) / mid.replace(0, np.nan)).median()
        info.append(f"구간 폭 중앙값: 중심값의 {w:.0%}")
        if w < 0.05:
            warn.append("구간이 매우 좁아요(중심값의 5% 미만). 포함률이 낮을 수 있어요.")
    store = ROOT / "outputs" / "store.sqlite"
    if store.exists() and "대상월" in keys:
        from kit.store import load_tables
        T = load_tables(store)
        s = T.sales[T.sales["구분"].fillna("정상") == "정상"] if "구분" in T.sales.columns else T.sales
        unit = [k for k in keys if k != "대상월" and k in s.columns]
        mid_col = trio[1] if len(trio) == 3 else (vals[0] if vals else None)
        if unit and mid_col:
            act = s.groupby(unit + ["월"])["톤"].sum()
            ly = [act.get(tuple(r[u] for u in unit) + (to_period(r["대상월"]) - 12,), np.nan) for _, r in sub.iterrows()]
            ratio = num[mid_col] / pd.Series(ly, index=sub.index)
            odd = sub[(ratio > a.max_ratio) | (ratio < 1 / a.max_ratio)]
            if len(odd):
                warn.append(f"전년 같은 달 실적 대비 {a.max_ratio}배 넘게 다른 행 {len(odd)}개(예: {odd[keys].head(3).values.tolist()}) — 의도한 값인지 확인")
    if a.prev:
        prev, _, _ = read(a.prev)
        c = [x for x in vals if x in prev.columns and x in sub.columns]
        if c and set(keys) <= set(prev.columns):
            j = sub.merge(prev, on=keys, how="outer", suffixes=("", "_이전"))
            for col in c[:1]:
                d = pd.to_numeric(j[col], errors="coerce") - pd.to_numeric(j[col + "_이전"], errors="coerce")
                info.append(f"이전 제출 대비 {col} 합계 변화 {d.sum():+,.1f}, 바뀐 행 {int((d.abs() > 1e-6).sum())}개")
    print("== 정보"); [print("  -", x) for x in info]
    print("== 경고"); [print("  -", x) for x in warn] if warn else print("  (없음)")
    print("== 오류"); [print("  -", x) for x in err] if err else print("  (없음)")
    print("\n결과:", "제출 가능 ✓" if not err else "고쳐야 해요 ✗")
    sys.exit(1 if err else 0)


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""데이터 프로파일링: 처음 받은 자료에서 정제가 필요한 곳을 찾아 적는다.

사용: python -m kit.profile data/raw  ->  outputs/profile.md
"""
from __future__ import annotations

import datetime as dt
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

from . import clean, io
from .core import md_table

DATE_HINT = ("월", "일자", "날짜", "date", "ym", "기간", "month", "period")
UNIT_HINT = ("단위", "unit", "uom")
PLACEHOLDER = {"-", "--", "N/A", "NA", "NONE", "None", "null", "NULL", ""}


def _kind(v) -> str:
    if clean._isnull(v):
        return "빈값"
    if isinstance(v, bool):
        return "논리"
    if isinstance(v, (int, np.integer)):
        return "정수"
    if isinstance(v, (float, np.floating)):
        return "실수"
    if isinstance(v, (dt.datetime, dt.date, pd.Timestamp)):
        return "날짜"
    return "문자"


def profile_frame(df: pd.DataFrame, name: str = "") -> dict:
    """표 하나를 훑어 열별 요약과 의심 항목을 돌려준다."""
    cols, suspects = [], []
    n = len(df)
    dup = int(df.duplicated().sum()) if n else 0
    if dup:
        suspects.append(f"완전히 같은 행 {dup}개")
    for c in df.columns:
        s = df[c]
        kinds = Counter(s.map(_kind))
        nonnull = s.dropna()
        info = {"열": c, "빈값": int(kinds.get("빈값", 0)), "고유값": int(nonnull.astype(str).nunique()),
                "형식": ", ".join(f"{k} {v}" for k, v in kinds.most_common() if k != "빈값"),
                "예시": ", ".join(map(lambda v: repr(v)[:18], nonnull.head(3).tolist()))}
        low = str(c).lower()
        texts = nonnull[nonnull.map(lambda v: isinstance(v, str))]
        # 날짜 형식 혼재
        if any(h in low for h in DATE_HINT) and len(nonnull):
            mk = Counter(nonnull.map(clean.month_kind))
            if len(mk) > 1 or "해석 불가" in mk:
                suspects.append(f"[{c}] 날짜 형식 혼재: " + ", ".join(f"{k} {v}" for k, v in mk.most_common()))
        # 문자로 저장된 숫자
        num_like = int((kinds.get("정수", 0) + kinds.get("실수", 0)))
        txt_num = int(texts.map(clean.is_text_number).sum()) if len(texts) else 0
        if txt_num and num_like:
            ex = texts[texts.map(clean.is_text_number)].head(3).tolist()
            suspects.append(f"[{c}] 문자로 저장된 숫자 {txt_num}개 (예: {ex})")
        # 단위 혼재
        if any(h in low for h in UNIT_HINT) and nonnull.astype(str).str.strip().str.upper().nunique() > 1:
            suspects.append(f"[{c}] 단위 혼재: {nonnull.astype(str).str.strip().str.upper().value_counts().to_dict()}")
        # 음수
        nums = pd.to_numeric(nonnull.map(clean.to_number), errors="coerce") if (num_like or txt_num) else pd.Series(dtype=float)
        if len(nums) and (nums < 0).sum():
            suspects.append(f"[{c}] 음수 {int((nums < 0).sum())}개 (반품·취소 여부 확인)")
        # 빈값이 일부만 있는 수치 열
        if kinds.get("빈값", 0) and (num_like + txt_num) > 0.5 * n:
            suspects.append(f"[{c}] 수치 열에 빈값 {kinds['빈값']}개")
        # 표기 변형, 앞뒤 공백, 자리 표시
        if len(texts):
            ws = int((texts != texts.str.strip()).sum())
            ph = int(texts.str.strip().isin(PLACEHOLDER).sum())
            if ws:
                suspects.append(f"[{c}] 앞뒤 공백이 있는 값 {ws}개")
            if ph:
                suspects.append(f"[{c}] '-' 같은 자리 표시 값 {ph}개 (빈값과 같은 뜻인지 확인)")
            if 1 < texts.nunique() <= 300:
                groups: dict[str, set] = {}
                for v in texts.unique():
                    groups.setdefault(clean.label_key(v), set()).add(v)
                var = {k: sorted(g) for k, g in groups.items() if k and len(g) > 1}
                if var:
                    ex = list(var.values())[:3]
                    suspects.append(f"[{c}] 같은 대상을 다르게 적은 표기 {len(var)}묶음 (예: {ex})")
        cols.append(info)
    return {"이름": name, "행": n, "열": df.shape[1], "중복행": dup, "열요약": pd.DataFrame(cols), "의심": suspects}


def profile_dir(raw_dir, out_md=None) -> str:
    """폴더 전체를 프로파일링해 마크다운 문서로 만든다."""
    raw_dir = Path(raw_dir)
    inv = io.inventory(raw_dir)
    lines = [f"# 데이터 프로파일 ({raw_dir})", "", "## 파일 목록", "", md_table(inv) if len(inv) else "(파일 없음)", ""]
    all_suspects = []
    for p in sorted(raw_dir.rglob("*")):
        if not p.is_file() or p.name.startswith(("~$", ".")):
            continue
        ext = p.suffix.lower()
        try:
            if ext in io.EXCEL_EXT:
                sheets = [(sh, io.read_excel_any(p, sh)) for sh in pd.ExcelFile(p).sheet_names]
            elif ext in io.TEXT_EXT:
                sheets = [("", io.read_csv_any(p))]
            else:
                continue
        except Exception as e:
            lines += [f"## {p.name}", "", f"읽기 실패: {e}", ""]
            continue
        for sh, df in sheets:
            title = f"{p.relative_to(raw_dir)}" + (f" / {sh}" if sh else "")
            pr = profile_frame(df, title)
            lines += [f"## {title}", "", f"행 {pr['행']:,} · 열 {pr['열']}" + (f" · 머리글 {df.attrs.get('header_row', 0) + 1}행" if sh else ""), ""]
            if pr["의심"]:
                lines += ["**의심 항목**", ""] + [f"- {s}" for s in pr["의심"]] + [""]
                all_suspects += [f"{title}: {s}" for s in pr["의심"]]
            if len(pr["열요약"]):
                lines += [md_table(pr["열요약"]), ""]
    head = ["## 의심 항목 모음", ""] + ([f"- {s}" for s in all_suspects] if all_suspects else ["(없음)"]) + [""]
    text = "\n".join(lines[:5] + head + lines[5:])
    if out_md:
        Path(out_md).parent.mkdir(parents=True, exist_ok=True)
        Path(out_md).write_text(text, encoding="utf-8")
    return text


if __name__ == "__main__":
    src = sys.argv[1] if len(sys.argv) > 1 else "data/raw"
    out = sys.argv[2] if len(sys.argv) > 2 else "outputs/profile.md"
    profile_dir(src, out)
    print(f"프로파일을 {out} 에 저장했습니다.")

# -*- coding: utf-8 -*-
"""처음 보는 파일을 안전하게 읽는다: 인코딩·구분자·머리글 행을 추정한다."""
from __future__ import annotations

import csv
from pathlib import Path

import pandas as pd

ENCODINGS = ("utf-8-sig", "cp949", "euc-kr", "utf-16", "latin1")
EXCEL_EXT = {".xlsx", ".xlsm", ".xls"}
TEXT_EXT = {".csv", ".tsv", ".txt", ".psv"}


def sniff_csv(path) -> tuple[str, str]:
    """(인코딩, 구분자)를 추정한다."""
    raw = Path(path).read_bytes()[:20000]
    for enc in ENCODINGS:
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        enc, text = "latin1", raw.decode("latin1")
    first = [ln for ln in text.splitlines() if ln.strip()][:5]
    counts = {d: min((ln.count(d) for ln in first), default=0) for d in (",", "|", "\t", ";")}
    sep = max(counts, key=counts.get) if max(counts.values(), default=0) > 0 else ","
    return enc, sep


def read_csv_any(path, **kw) -> pd.DataFrame:
    enc, sep = sniff_csv(path)
    kw.setdefault("dtype", object)
    return pd.read_csv(path, encoding=enc, sep=sep, quoting=csv.QUOTE_MINIMAL, **kw)


def find_header_row(path, sheet=0, max_scan: int = 20) -> int:
    """엑셀 시트에서 머리글이 있는 행 번호(0부터)를 추정한다.

    제목·주석 줄을 건너뛰기 위해, 글자 칸이 충분히 많고 바로 아래에 값이 있는 첫 행을 고른다.
    """
    top = pd.read_excel(path, sheet_name=sheet, header=None, nrows=max_scan, dtype=object)
    if top.empty:
        return 0
    filled = top.notna().sum(axis=1)
    width = int(filled.max())
    for i in range(len(top) - 1):
        row = top.iloc[i]
        texts = sum(isinstance(v, str) and v.strip() != "" for v in row)
        if texts >= max(2, int(0.6 * width)) and filled.iloc[i + 1] >= max(1, int(0.5 * texts)):
            return i
    return 0


def read_excel_any(path, sheet=0, header="auto", **kw) -> pd.DataFrame:
    h = find_header_row(path, sheet) if header == "auto" else header
    kw.setdefault("dtype", object)
    df = pd.read_excel(path, sheet_name=sheet, header=h, **kw)
    df.columns = [str(c).strip() for c in df.columns]
    df.attrs["header_row"] = h
    return df


def read_any(path, sheet=0, **kw) -> pd.DataFrame:
    p = Path(path)
    if p.suffix.lower() in EXCEL_EXT:
        return read_excel_any(p, sheet, **kw)
    return read_csv_any(p, **kw)


def inventory(raw_dir) -> pd.DataFrame:
    """폴더 안의 모든 표 파일과 시트를 훑어 크기와 열 이름을 적는다."""
    rows = []
    for p in sorted(Path(raw_dir).rglob("*")):
        if not p.is_file() or p.name.startswith(("~$", ".")):
            continue
        ext = p.suffix.lower()
        rel = str(p.relative_to(raw_dir))
        try:
            if ext in EXCEL_EXT:
                for sh in pd.ExcelFile(p).sheet_names:
                    df = read_excel_any(p, sh)
                    rows.append({"파일": rel, "시트": sh, "행": len(df), "열": df.shape[1], "머리글행": df.attrs["header_row"] + 1,
                                 "열이름": ", ".join(df.columns[:30])})
            elif ext in TEXT_EXT:
                enc, sep = sniff_csv(p)
                df = read_csv_any(p)
                rows.append({"파일": rel, "시트": f"(인코딩 {enc}, 구분자 {sep!r})", "행": len(df), "열": df.shape[1], "머리글행": 1,
                             "열이름": ", ".join(map(str, df.columns[:30]))})
            else:
                rows.append({"파일": rel, "시트": "(표 아님)", "행": None, "열": None, "머리글행": None,
                             "열이름": f"{p.stat().st_size / 1024:.0f} KB"})
        except Exception as e:  # 읽지 못한 파일도 목록에는 남긴다
            rows.append({"파일": rel, "시트": "(읽기 실패)", "행": None, "열": None, "머리글행": None, "열이름": str(e)[:120]})
    return pd.DataFrame(rows)

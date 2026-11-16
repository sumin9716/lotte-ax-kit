# -*- coding: utf-8 -*-
"""정제 도우미. 원본은 고치지 않고, 무엇을 얼마나 바꿨는지 CleaningLog로 남긴다."""
from __future__ import annotations

import datetime as dt
import re
from collections import Counter

import numpy as np
import pandas as pd

# ------------------------------------------------------------------ 월·날짜
_YM = re.compile(r"^\s*(\d{4})\s*[-./년]?\s*(\d{1,2})\s*월?(?:\s*[-./]?\s*\d{1,2}\s*일?)?\s*$")
_YMD8 = re.compile(r"^\s*(\d{4})(\d{2})(\d{2})\s*$")
_YM6 = re.compile(r"^\s*(\d{4})(\d{2})\s*$")


def _isnull(v) -> bool:
    return v is None or (isinstance(v, float) and np.isnan(v)) or v is pd.NaT


def month_kind(v) -> str:
    """값이 어떤 형식의 날짜인지 이름을 붙인다(프로파일링용)."""
    if _isnull(v):
        return "빈값"
    if isinstance(v, pd.Period):
        return "Period"
    if isinstance(v, (dt.datetime, dt.date, pd.Timestamp)):
        return "날짜"
    if isinstance(v, (int, np.integer)) or (isinstance(v, float) and float(v).is_integer()):
        n = len(str(int(v)))
        return {6: "정수 YYYYMM", 8: "정수 YYYYMMDD"}.get(n, "정수(기타)")
    s = str(v).strip()
    if _YM6.match(s):
        return "문자 YYYYMM"
    if _YMD8.match(s):
        return "문자 YYYYMMDD"
    if _YM.match(s):
        return "문자 YYYY-MM 계열"
    return "해석 불가"


def to_period(v):
    """여러 형식의 날짜를 월 Period로 바꾼다. 해석하지 못하면 NaT."""
    if _isnull(v):
        return pd.NaT
    if isinstance(v, pd.Period):
        return v.asfreq("M")
    if isinstance(v, (dt.datetime, dt.date, pd.Timestamp)):
        return pd.Period(year=v.year, month=v.month, freq="M")
    if isinstance(v, (int, np.integer)) or (isinstance(v, float) and float(v).is_integer()):
        v = str(int(v))
    s = str(v).strip()
    m = _YM6.match(s) or _YMD8.match(s) or _YM.match(s)
    if m:
        y, mo = int(m.group(1)), int(m.group(2))
        if 1900 <= y <= 2100 and 1 <= mo <= 12:
            return pd.Period(year=y, month=mo, freq="M")
        return pd.NaT
    try:
        t = pd.to_datetime(s)
        return pd.Period(year=t.year, month=t.month, freq="M")
    except Exception:
        return pd.NaT


def to_period_series(s: pd.Series) -> pd.Series:
    out = s.map(to_period)
    return out


# ------------------------------------------------------------------ 숫자·단위
def to_number(v) -> float:
    """'1,234', ' 12.5 ', '(300)', '300-'(SAP 음수), '-' 같은 표기를 숫자로 바꾼다."""
    if _isnull(v):
        return np.nan
    if isinstance(v, (int, float, np.integer, np.floating)) and not isinstance(v, bool):
        return float(v)
    s = str(v).strip().replace(",", "").replace(" ", "").replace(" ", "")
    if s in ("", "-", "--", "N/A", "NA", "NONE", "None", "null", "NULL", "nan"):
        return np.nan
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg, s = True, s[1:-1]
    if s.endswith("-"):
        neg, s = True, s[:-1]
    s = s.rstrip("%")
    try:
        x = float(s)
    except ValueError:
        return np.nan
    return -x if neg else x


def is_text_number(v) -> bool:
    """문자로 저장된 숫자인지."""
    return isinstance(v, str) and not np.isnan(to_number(v))


UNIT_TO_TON = {"TON": 1.0, "T": 1.0, "MT": 1.0, "톤": 1.0, "KG": 1e-3, "KGS": 1e-3, "킬로그램": 1e-3,
               "G": 1e-6, "LB": 0.00045359237, "LBS": 0.00045359237, "KT": 1e3, "천톤": 1e3}


def to_ton(qty, unit) -> pd.Series:
    """수량과 단위 열을 받아 톤으로 통일한다. 모르는 단위는 NaN으로 남긴다."""
    q = pd.Series(qty).map(to_number)
    f = pd.Series(unit).astype(str).str.strip().str.upper().map(UNIT_TO_TON)
    return q * f.values


# ------------------------------------------------------------------ 표기 통일
def label_key(v) -> str:
    """표기 변형을 묶기 위한 비교용 열쇠: 공백·기호·법인 표기를 걷어 낸다."""
    if _isnull(v):
        return ""
    s = str(v).strip()
    if s in ("-", "--", "N/A", "NA", "NONE", "None", "미상", "없음"):
        return ""
    s = re.sub(r"\(주\)|㈜|주식회사|Co\.,?\s*Ltd\.?|Inc\.?|Corp\.?", "", s, flags=re.I)
    s = re.sub(r"[\s\-_./()·]", "", s).upper()
    return s[:-1] if len(s) > 1 and s.endswith("사") else s


def suggest_label_map(values: pd.Series) -> pd.DataFrame:
    """표기 변형마다 표준 표기를 제안한다. 자동 적용하지 말고 표를 보고 확정한다."""
    vc = values.map(lambda v: "" if _isnull(v) else str(v)).value_counts()
    groups: dict[str, list] = {}
    for raw, n in vc.items():
        groups.setdefault(label_key(raw), []).append((raw, n))
    rows = []
    for key, items in groups.items():
        best = max(items, key=lambda x: (x[1], -len(x[0])))[0].strip() if key else ""
        for raw, n in items:
            rows.append({"원표기": raw, "건수": int(n), "제안표준": best, "변형": raw != best})
    return pd.DataFrame(rows).sort_values(["제안표준", "건수"], ascending=[True, False]).reset_index(drop=True)


def apply_label_map(values: pd.Series, table: pd.DataFrame) -> pd.Series:
    m = dict(zip(table["원표기"], table["제안표준"]))
    return values.map(lambda v: m.get("" if _isnull(v) else str(v), "" if _isnull(v) else str(v).strip()))


# ------------------------------------------------------------------ 결측 보완
def impute_qty_from_amount(df: pd.DataFrame, qty: str, amount: str, by: list[str]) -> tuple[pd.DataFrame, int]:
    """수량이 비고 금액만 있는 행을 같은 묶음의 평균 단가로 채운다. (채운 표, 채운 행 수)"""
    df = df.copy()
    ok = df[qty].notna() & (df[qty] > 0) & df[amount].notna()
    g = df[ok].groupby(by)
    price = (g[amount].sum() / g[qty].sum()).rename("_단가")
    miss = df[qty].isna() & df[amount].notna()
    if miss.any():
        j = df.loc[miss, by].merge(price.reset_index(), on=by, how="left")
        df.loc[miss, qty] = df.loc[miss, amount].astype(float).values / j["_단가"].values
    return df, int(miss.sum() - df.loc[miss, qty].isna().sum())


# ------------------------------------------------------------------ 기록
class CleaningLog:
    """정제 단계마다 행 수와 물량 합계를 적어 두고 표로 보여 준다."""

    def __init__(self, qty: str = "톤"):
        self.qty, self.rows = qty, []

    def step(self, name: str, df: pd.DataFrame, note: str = "") -> pd.DataFrame:
        q = float(pd.to_numeric(df[self.qty], errors="coerce").sum()) if self.qty in df.columns else float("nan")
        self.rows.append({"단계": name, "행": len(df), "물량": q, "비고": note})
        return df

    def table(self) -> pd.DataFrame:
        t = pd.DataFrame(self.rows)
        if len(t):
            t["행 증감"] = t["행"].diff().fillna(0).astype(int)
            t["물량 증감"] = t["물량"].diff().fillna(0.0).round(1)
            t["물량"] = t["물량"].round(1)
        return t[["단계", "행", "행 증감", "물량", "물량 증감", "비고"]] if len(t) else t


def month_format_report(s: pd.Series) -> dict:
    return dict(Counter(s.map(month_kind)))


def map_to_master(values: pd.Series, master) -> tuple[pd.Series, pd.DataFrame]:
    """표기 변형을 마스터의 정식 이름에 맞춘다. (바뀐 값, 대응표[원표기, 건수, 정식, 일치]).

    공백·기호·법인 표기·끝의 '사'를 걷어 낸 열쇠가 같으면 같은 대상으로 본다. 빈값·'-'는 빈 문자열.
    """
    keymap = {label_key(m): m for m in master if not _isnull(m)}
    raw = values.map(lambda v: "" if _isnull(v) else str(v))
    vc = raw.value_counts()
    rows = []
    for r, n in vc.items():
        k = label_key(r)
        rows.append({"원표기": r, "건수": int(n), "정식": keymap.get(k, "" if k == "" else None), "일치": k == "" or k in keymap})
    table = pd.DataFrame(rows)
    m = dict(zip(table["원표기"], table["정식"]))
    return raw.map(lambda v: m.get(v) if m.get(v) is not None else v.strip()), table


def expand_schedule(row: dict, schedule, col: str = "점유율") -> list[dict]:
    """기간마다 값이 다른 기준 정보(예: 스펙 전환 램프)를 효력 기간이 있는 행들로 펼친다.

    schedule = [(시작월, 종료월, 값), ...]  시작·종료에 None을 주면 열린 끝.
    예) 2026-05~08 단계적 전환: [(None,'2026-04',.55), ('2026-05','2026-05',.44), ...]
    """
    out = []
    for s, e, v in schedule:
        r = dict(row)
        r["시작월"] = to_period(s) if s else pd.NaT
        r["종료월"] = to_period(e) if e else pd.NaT
        r[col] = v
        out.append(r)
    return out

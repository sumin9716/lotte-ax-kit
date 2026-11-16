# -*- coding: utf-8 -*-
"""표준 테이블을 SQLite 파일 하나에 저장하고 다시 읽는다(마스터·거래 데이터를 한곳에)."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

from .core import MONTH_COLS, Tables


def save_tables(tables: Tables, path="outputs/store.sqlite") -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as con:
        for name, df in tables.items():
            if not isinstance(df, pd.DataFrame):
                continue
            out = df.copy()
            for c in out.columns:
                if c in MONTH_COLS:
                    out[c] = out[c].map(lambda v: None if pd.isna(v) else str(v))
            out.to_sql(name, con, if_exists="replace", index=False)
    return path


def load_tables(path="outputs/store.sqlite") -> Tables:
    t = Tables()
    with sqlite3.connect(path) as con:
        names = [r[0] for r in con.execute("select name from sqlite_master where type='table'")]
        for name in names:
            df = pd.read_sql(f'select * from "{name}"', con)
            for c in df.columns:
                if c in MONTH_COLS:
                    df[c] = df[c].map(lambda v: pd.NaT if v is None else pd.Period(v, "M"))
            t[name] = df
    return t.coerce()


def query(sql: str, path="outputs/store.sqlite") -> pd.DataFrame:
    """읽기 전용 조회. 탐색할 때 쓴다."""
    with sqlite3.connect(f"file:{Path(path)}?mode=ro", uri=True) as con:
        return pd.read_sql(sql, con)

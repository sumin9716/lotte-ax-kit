# -*- coding: utf-8 -*-
"""점검 스크립트 공통: 표준 테이블을 저장소(outputs/store.sqlite) 또는 어댑터에서 읽는다."""
import importlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from kit.store import load_tables  # noqa: E402


def add_source_args(ap):
    ap.add_argument("--store", default=str(ROOT / "outputs" / "store.sqlite"), help="표준 테이블 저장소")
    ap.add_argument("--adapter", default=None, help="저장소 대신 어댑터로 새로 만든다(예: adapters.contest)")
    ap.add_argument("--raw", default=None, help="어댑터에 줄 원본 폴더(기본 data/raw)")
    ap.add_argument("--out", default=str(ROOT / "outputs"), help="결과 폴더")


def load(a):
    if a.adapter:
        return importlib.import_module(a.adapter).build(a.raw or str(ROOT / "data" / "raw"))
    p = Path(a.store)
    if not p.exists():
        sys.exit(f"{p} 가 없어요. 먼저 scripts/py scripts/run_pipeline.py 를 실행하거나 --adapter 를 주세요.")
    return load_tables(p)


def meta(out_dir) -> dict:
    p = Path(out_dir) / "run_meta.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def normal_sales(T):
    s = T.sales
    return s[s["구분"].fillna("정상") == "정상"] if "구분" in s.columns else s

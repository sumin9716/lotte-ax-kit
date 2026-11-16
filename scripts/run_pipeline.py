#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""전체 실행: 어댑터로 표준 테이블을 만들고 예측·검증·구간·경고·제출 파일까지 만든다.

    python scripts/run_pipeline.py                         # 모의 과제팩(data/raw) 기본 실행
    python scripts/run_pipeline.py --adapter adapters.contest --raw data/raw --origin 2026-10
    python scripts/run_pipeline.py --store outputs/store.sqlite   # 어댑터 없이 저장된 테이블로
"""
import argparse
import glob
import importlib
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from kit import pipeline  # noqa: E402
from kit.store import load_tables  # noqa: E402


def first(pattern):
    hits = sorted(glob.glob(pattern, recursive=True))
    return hits[0] if hits else None


def main(argv=None):
    ap = argparse.ArgumentParser(description="수요예측 파이프라인 전체 실행")
    ap.add_argument("--adapter", default="adapters.mock_pack", help="표준 테이블을 만드는 모듈(build(root) 함수)")
    ap.add_argument("--raw", default=str(ROOT / "data" / "sample" / "mock_pack"), help="원본 자료 폴더(본선: data/raw)")
    ap.add_argument("--store", default=None, help="어댑터 대신 이 SQLite 저장소를 읽는다")
    ap.add_argument("--origin", default=None, help="예측 원점(실적 마지막 달). 기본: 자료의 마지막 달")
    ap.add_argument("--keys", default="예측단위,제품군", help="예측 단위 열(쉼표로)")
    ap.add_argument("--horizons", default="1,2,3")
    ap.add_argument("--out", default=str(ROOT / "outputs"))
    ap.add_argument("--template1", default=None, help="과제 1 제출 양식 CSV(기본: raw 폴더에서 '*제출양식*1*.csv' 검색)")
    ap.add_argument("--template2", default=None, help="과제 2 제출 양식 CSV(기본: '*제출양식*2*.csv')")
    a = ap.parse_args(argv)
    t0 = time.time()
    if a.store:
        T = load_tables(a.store)
    else:
        T = importlib.import_module(a.adapter).build(a.raw)
    t1 = a.template1 or first(str(Path(a.raw) / "**" / "*제출양식*1*.csv"))
    t2 = a.template2 or first(str(Path(a.raw) / "**" / "*제출양식*2*.csv"))
    pipeline.run(T, a.origin, a.keys.split(","), [int(h) for h in a.horizons.split(",")], a.out, template1=t1, template2=t2)
    print(f"걸린 시간 {time.time() - t0:.0f}초")


if __name__ == "__main__":
    main()

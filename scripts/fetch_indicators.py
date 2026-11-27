#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""외부 지표 미리 받기 → data/external/indicators.csv (표준 형식: 지표, 기준월, 값, 발표월, 출처)

    python scripts/fetch_indicators.py fred                     # 아래 FRED 목록을 키 없이 받기
    python scripts/fetch_indicators.py normalize 파일.csv --name 가전생산지수 --date-col 시점 --value-col 값 --lag 1
                                                                # KOSIS·ECOS·관세청에서 직접 내려받은 CSV를 표준 형식으로 추가

※ 2026-11-16에 6개 시리즈 모두 내려받기를 확인했어요(키 불필요). 미국 산업생산은 한 달 반쯤 늦게 나와요.
   국내 지표(KOSIS·ECOS·관세청)는 화면에서 CSV로 받아 normalize로 넣으세요.
"""
import argparse
import io
import sys
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from kit.clean import to_number, to_period  # noqa: E402

OUT = ROOT / "data" / "external" / "indicators.csv"
# (지표 이름, FRED ID, 발표 지연 개월, 메모)
FRED = [
    ("미국_가전생산지수", "IPG3352S", 1, "Industrial Production: Household Appliance (NAICS 3352), 2017=100, SA"),
    ("미국_자동차부품생산지수", "IPG3361T3S", 1, "Industrial Production: Motor Vehicles and Parts (NAICS 3361-3), SA"),
    ("미국_전자기기생산지수", "IPG334S", 1, "Industrial Production: Computer and Electronic Product (NAICS 334), SA"),
    ("미국_산업생산지수", "INDPRO", 1, "Industrial Production: Total Index, SA"),
    ("브렌트유_USD", "POILBREUSDM", 1, "Global price of Brent Crude (IMF), USD/bbl, monthly"),
    ("원달러환율", "EXKOUS", 1, "KRW per USD, monthly average"),
]
# 직접 내려받을 곳(키 발급 또는 화면에서 CSV 내려받기)
MANUAL = """
- KOSIS(통계청) 광업제조업동향조사: 업종별 생산지수(가전·자동차·전자부품), 월, 약 1개월 뒤 발표
- 한국은행 ECOS: 경제심리지수, 제조업 업황 BSI, 환율 (API 키 무료 발급)
- 관세청 수출입 무역통계: HS 3903(스티렌 중합체=ABS 포함), 3907(폴리카보네이트 등) 월별 수출입 물량·금액
- 한국자동차모빌리티산업협회(KAMA) 월별 자동차 생산
"""


def save(df: pd.DataFrame):
    OUT.parent.mkdir(parents=True, exist_ok=True)
    if OUT.exists():
        old = pd.read_csv(OUT, encoding="utf-8-sig")
        df = pd.concat([old[~old["지표"].isin(df["지표"].unique())], df], ignore_index=True)
    df.to_csv(OUT, index=False, encoding="utf-8-sig")
    print(f"저장: {OUT} ({df['지표'].nunique()}개 지표, {len(df)}행)")


def fred(start="2018-01"):
    rows, fails = [], []
    for name, sid, lag, _memo in FRED:
        url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}"
        try:
            raw = urllib.request.urlopen(url, timeout=20).read().decode("utf-8")
            d = pd.read_csv(io.StringIO(raw))
            d.columns = ["기준월", "값"]
            d["기준월"] = d["기준월"].map(to_period)
            d["값"] = d["값"].map(to_number)
            d = d.dropna()
            d = d[d["기준월"] >= pd.Period(start, "M")]
            d = d.assign(지표=name, 발표월=d["기준월"] + lag, 출처=f"FRED {sid}")
            rows.append(d)
            print(f"  [OK] {name} ({sid}) {d['기준월'].min()}~{d['기준월'].max()} {len(d)}개월")
        except Exception as e:
            fails.append(sid)
            print(f"  [!!] {name} ({sid}): {type(e).__name__}: {e}")
    if rows:
        out = pd.concat(rows)
        out["기준월"], out["발표월"] = out["기준월"].map(str), out["발표월"].map(str)
        save(out[["지표", "기준월", "값", "발표월", "출처"]])
    if fails:
        print("실패한 ID는 https://fred.stlouisfed.org 에서 검색해 확인하세요:", fails)
    print("\n직접 내려받으면 좋은 국내 지표:" + MANUAL)


def normalize(path, name, date_col, value_col, lag, source):
    from kit.io import read_any
    d = read_any(path)
    d = pd.DataFrame({"기준월": d[date_col].map(to_period), "값": d[value_col].map(to_number)}).dropna()
    d = d.assign(지표=name, 발표월=d["기준월"] + lag, 출처=source or Path(path).name)
    d["기준월"], d["발표월"] = d["기준월"].map(str), d["발표월"].map(str)
    save(d[["지표", "기준월", "값", "발표월", "출처"]])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fred")
    f.add_argument("--start", default="2018-01")
    n = sub.add_parser("normalize")
    n.add_argument("path")
    n.add_argument("--name", required=True)
    n.add_argument("--date-col", required=True)
    n.add_argument("--value-col", required=True)
    n.add_argument("--lag", type=int, default=1, help="발표 지연(개월)")
    n.add_argument("--source", default="")
    a = ap.parse_args()
    fred(a.start) if a.cmd == "fred" else normalize(a.path, a.name, a.date_col, a.value_col, a.lag, a.source)

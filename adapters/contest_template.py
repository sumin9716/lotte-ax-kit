# -*- coding: utf-8 -*-
"""본선 자료 어댑터 틀. 복사해서 쓴다:  cp adapters/contest_template.py adapters/contest.py

순서: (1) python -m kit.profile data/raw outputs/profile.md 로 파일·열·의심 항목을 본다
      (2) 아래 TODO마다 파일 이름과 열 이름을 채운다(없는 자료는 None으로 두면 그 신호를 건너뛴다)
      (3) python -m adapters.contest data/raw 로 정제 기록과 표준 테이블 요약을 확인한다
      (4) python scripts/run_pipeline.py --adapter adapters.contest --raw data/raw
표준 테이블의 열 이름은 kit/core.py 맨 위 설명을 따른다. 월 열은 clean.to_period, 수치 열은 clean.to_number.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from kit import clean, io
from kit.core import Tables, md_table

# 비고·메모를 규칙으로 옮긴 것(근거 문장을 주석으로). 예시는 adapters/mock_pack.py 참고
RAMPS: dict = {}   # (End Customer, 품목코드) -> [(시작월, 종료월, 점유율), ...]
MERGES: list = []  # [{"구코드": "C007", "신코드": "C005", "적용월": "2025-07"}]


def find(root: Path, pattern: str):
    hits = sorted(root.rglob(pattern))
    return hits[0] if hits else None


def build(root, log: clean.CleaningLog | None = None) -> Tables:
    root = Path(root)
    log = log or clean.CleaningLog()

    # ---------------------------------------------------------------- 판매 실적(필수)
    path = find(root, "*판매*.xlsx")  # TODO 파일 패턴
    raw = io.read_any(path, sheet=0)  # TODO 시트 이름. 머리글 행은 자동 추정(raw.attrs['header_row'])
    raw["원본행"] = raw.index + raw.attrs.get("header_row", 0) + 2
    df = raw.copy()
    COL = {"월": "기준월", "거래처코드": "거래처코드", "품목코드": "그레이드코드", "제품군": "제품군",
           "수량": "판매량", "단위": "단위", "금액": "매출액", "End Customer": "End Customer", "비고": "비고"}  # TODO 열 이름
    df["톤"] = clean.to_ton(df[COL["수량"]], df[COL["단위"]]) if COL.get("단위") in df else df[COL["수량"]].map(clean.to_number)
    log.step("원본", df)
    df = df[~df.drop(columns=["원본행"]).duplicated()]
    log.step("완전 중복 제거", df)
    df["월"] = df[COL["월"]].map(clean.to_period)
    log.step("월 변환", df, f"형식 {clean.month_format_report(raw[COL['월']])}, 실패 {int(df['월'].isna().sum())}")
    df["구분"] = "정상"
    if COL.get("비고") in df:  # TODO 반품·샘플·취소 표시 방법 확인(음수 수량, 별도 유형 코드일 수도)
        note = df[COL["비고"]].fillna("").astype(str)
        df["구분"] = np.select([note.str.contains("반품"), note.str.contains("샘플")], ["반품", "샘플"], "정상")
    if COL.get("금액") in df:
        df["금액"] = df[COL["금액"]].map(clean.to_number)
        ok = df["구분"] == "정상"
        filled, n = clean.impute_qty_from_amount(df[ok], "톤", "금액", [COL["거래처코드"], COL["품목코드"]])
        df = pd.concat([filled, df[~ok]]).sort_index()
        log.step("수량 빈 행 보완", df, f"{n}행")
    df["End Customer"] = df[COL["End Customer"]] if COL.get("End Customer") in df else ""
    # TODO 마스터가 있으면 clean.map_to_master(df["End Customer"], 마스터이름열) 로 표기 통일
    df["예측단위"] = np.where(df["End Customer"].fillna("").astype(str).str.strip() == "", "미상", df["End Customer"])
    sales = df.rename(columns={COL["거래처코드"]: "거래처코드", COL["품목코드"]: "품목코드", COL["제품군"]: "제품군"})
    sales = sales[["월", "거래처코드", "품목코드", "제품군", "예측단위", "End Customer", "톤", "구분", "원본행"]
                  + (["금액"] if "금액" in sales else [])].reset_index(drop=True)
    log.step("표준 sales", sales[sales["구분"] == "정상"], "정상 판매만 집계")

    # ---------------------------------------------------------------- 신호 자료(없으면 None)
    price_notice = None   # TODO 공지월, 적용월, 제품군, 변동률(0.04 = +4%)
    supply_issue = None   # TODO 발생월, 제품군, 출하가능비율(0.85)
    backlog = None        # TODO 기준월, 거래처코드, 제품군, 수주잔량_톤
    plan = None           # TODO 작성월, 대상월, End Customer, 모델군, 계획수량
    prod_actual = None    # TODO 월, End Customer, 모델군, 생산실적
    spec = None           # TODO End Customer, 모델군, 제품군, 원단위, 점유율, 시작월, 종료월 (RAMPS는 clean.expand_schedule)
    fcst = None           # TODO 작성월, 대상월, 차수, 담당자, 거래처코드, 제품군, FCST_톤
    memo = None           # TODO 작성일, 담당자, 거래처코드, 구분, 내용
    indicators = None     # TODO 지표, 기준월, 값, 발표월 (data/external/indicators.csv도 가능)

    T = Tables(sales=sales, price_notice=price_notice, supply_issue=supply_issue, backlog=backlog, plan=plan,
               prod_actual=prod_actual, spec=spec, fcst=fcst, memo=memo, indicators=indicators,
               customer_merge=pd.DataFrame(MERGES) if MERGES else None)
    T["cleaning_log"] = log.table()
    return T.coerce()


if __name__ == "__main__":
    T = build(sys.argv[1] if len(sys.argv) > 1 else "data/raw")
    print(md_table(T["cleaning_log"]))
    print(md_table(T.summary()[["테이블", "행", "기간"]]))
    print("검증:", T.validate() or "통과")

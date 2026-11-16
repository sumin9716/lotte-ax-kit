# -*- coding: utf-8 -*-
"""모의 본선 과제팩 → 표준 테이블.

본선 당일에는 이 파일을 복사해(adapters/contest.py) 받은 자료에 맞게 고친다.
고칠 곳은 '파일 찾기', '열 이름 대응', '비고를 규칙으로 옮긴 부분(RAMPS, MERGES)' 세 군데다.

    python -m adapters.mock_pack <과제팩 폴더> [--store outputs/store.sqlite]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from kit import clean, io
from kit.core import Tables, md_table

# 스펙 시트 비고를 사람이 읽고 효력 기간 규칙으로 옮긴 것(근거 문장을 함께 남긴다).
#   (End Customer, 그레이드) -> [(시작월, 종료월, 점유율), ...]
RAMPS = {
    ("가전A사", "ABS-HG-0760"): [  # "2026-05~09 차세대 그레이드로 순차 전환, 2026-09 이후 전량 대체"
        (None, "2026-04", .55), ("2026-05", "2026-05", .44), ("2026-06", "2026-06", .33),
        ("2026-07", "2026-07", .22), ("2026-08", "2026-08", .11)],
    ("가전A사", "ABS-HG-0780"): [  # "2026-05 신규 스펙인. 점유율은 전환 완료 후 기준"
        ("2026-05", "2026-05", .116), ("2026-06", "2026-06", .232), ("2026-07", "2026-07", .348),
        ("2026-08", "2026-08", .464), ("2026-09", None, .58)],
    ("가전B사", "ABS-HG-0760"): [  # "2025-05까지 약 35%. 2025-06 일부 모델이 경쟁사 소재로 전환"
        (None, "2025-05", .35), ("2025-06", None, .25)],
    ("자동차A사", "SEP-PPS-9000"): [  # "2026-06 초도 납품 후 확대 중. 2026-12 신차 양산 시 60% 목표"
        ("2026-06", "2026-06", .15), ("2026-07", "2026-07", .25), ("2026-08", "2026-08", .35),
        ("2026-09", "2026-09", .45), ("2026-10", "2026-11", .50), ("2026-12", None, .60)],
}
# 거래처마스터 비고: "2025-07 성형3사(C007)가 성형1사(C005)에 흡수합병"
MERGES = [{"구코드": "C007", "신코드": "C005", "적용월": "2025-07"}]


def _find(root: Path, pattern: str) -> Path:
    hits = sorted(root.rglob(pattern))
    if not hits:
        raise FileNotFoundError(f"{root} 아래에서 '{pattern}' 파일을 찾지 못했습니다.")
    return hits[0]


def _months(df, cols):
    for c in cols:
        df[c] = df[c].map(clean.to_period)
    return df


def build(root, log: clean.CleaningLog | None = None) -> Tables:
    root = Path(root)
    log = log or clean.CleaningLog()
    xlsx = _find(root, "*판매데이터*.xlsx")
    sheet = lambda name, **kw: io.read_excel_any(xlsx, name, **kw)  # noqa: E731

    # ---------------------------------------------------------------- 기준 정보
    grade = sheet("품목마스터")
    old = {o: g for g, o in zip(grade["그레이드코드"], grade["구코드"]) if isinstance(o, str) and o.strip()}
    fam = dict(zip(grade["그레이드코드"], grade["제품군"]))
    cust = sheet("거래처마스터")
    ecm = sheet("EndCustomer마스터")

    # ---------------------------------------------------------------- 판매실적
    raw = sheet("판매실적")
    raw["원본행"] = raw.index + raw.attrs["header_row"] + 2  # 엑셀에서 보이는 행 번호
    df = raw.copy()
    df["톤"] = clean.to_ton(df["판매량"], df["단위"])
    log.step("원본", df, f"머리글 {raw.attrs['header_row'] + 1}행")
    body = [c for c in df.columns if c != "원본행"]
    df = df[~df.duplicated(subset=body)]
    log.step("완전 중복 제거", df)
    df["월"] = df["기준월"].map(clean.to_period)
    bad = int(df["월"].isna().sum())
    log.step("기준월 → 월", df, f"형식 {clean.month_format_report(raw['기준월'])}, 해석 실패 {bad}")
    df["그레이드코드"] = df["그레이드코드"].map(lambda g: old.get(g, g))
    log.step("구코드 → 신코드", df, f"{old}")
    df["제품군"] = df["그레이드코드"].map(fam).fillna(df["제품군"])
    df["비고"] = df["비고"].fillna("").astype(str)
    df["구분"] = np.select([df["비고"].str.contains("반품"), df["비고"].str.contains("샘플")], ["반품", "샘플"], "정상")
    df["금액"] = df["매출액(백만원)"].map(clean.to_number)
    ok = df["구분"] == "정상"  # 반품·샘플은 단가를 왜곡하므로 정상 행끼리만 단가를 잰다
    filled, n = clean.impute_qty_from_amount(df[ok], "톤", "금액", ["거래처코드", "그레이드코드"])
    df = pd.concat([filled, df[~ok]]).sort_index()
    log.step("판매량 빈 행 보완", df, f"{n}행을 같은 거래처·그레이드 평균 단가로 채움")
    ec, table = clean.map_to_master(df["End Customer"], ecm["End Customer"])
    df["End Customer"] = ec
    unknown = table[~table["일치"]]
    log.step("End Customer 표기 통일", df, f"{int((table['원표기'] != table['정식']).sum())}개 표기 → 마스터 이름"
             + (f", 마스터에 없는 표기 {unknown['원표기'].tolist()}" if len(unknown) else ""))
    df["예측단위"] = np.where(df["End Customer"] == "", "미상_" + df["거래처유형"].astype(str), df["End Customer"])
    normal = df[df["구분"] == "정상"]
    log.step("반품·샘플 제외(정상 판매만)", normal, f"반품 {int((df['구분'] == '반품').sum())}, 샘플 {int((df['구분'] == '샘플').sum())}")
    sales = df[["월", "거래처코드", "그레이드코드", "제품군", "예측단위", "End Customer", "거래처유형", "톤", "금액", "구분", "원본행"]]
    sales = sales.rename(columns={"그레이드코드": "품목코드"}).reset_index(drop=True)

    # ---------------------------------------------------------------- 신호 자료
    notice = _months(sheet("가격공지"), ["공지월", "적용월"])
    notice["변동률"] = notice["변동률_%"].map(clean.to_number) / 100
    supply = _months(sheet("공급이슈"), ["발생월"])
    supply["출하가능비율"] = supply["출하가능비율_%"].map(clean.to_number) / 100
    backlog = _months(sheet("수주잔량"), ["기준월"]).rename(columns={"월말수주잔량_톤": "수주잔량_톤"})
    plan = _months(sheet("고객생산계획"), ["작성월", "대상월"]).rename(columns={"계획수량_천대": "계획수량"})
    prod = _months(sheet("고객생산실적"), ["기준월"]).rename(columns={"기준월": "월", "생산실적_천대": "생산실적"})
    inv = _months(sheet("고객재고보고"), ["기준월"])

    spec_rows = []
    for r in sheet("스펙인_원단위").to_dict("records"):
        base = {"End Customer": r["End Customer"], "모델군": r["모델군"], "제품군": fam.get(r["그레이드코드"]),
                "품목코드": r["그레이드코드"], "원단위": clean.to_number(r["원단위_kg대"]),
                "점유율": clean.to_number(r["당사점유율_추정_%"]) / 100, "근거": r.get("비고")}
        sched = RAMPS.get((r["End Customer"], r["그레이드코드"]))
        spec_rows += clean.expand_schedule(base, sched) if sched else [{**base, "시작월": pd.NaT, "종료월": pd.NaT}]
    spec = pd.DataFrame(spec_rows)

    memo_path = _find(root, "*메모*.csv")
    memo = io.read_csv_any(memo_path)
    memo["월"] = memo["작성일"].map(clean.to_period)

    ind_path = _find(root, "*외부지표*.csv")
    wide = io.read_csv_any(ind_path)
    wide["기준월"] = wide["기준월"].map(clean.to_period)
    long = wide.melt(id_vars=["기준월", "통계구분"], var_name="지표", value_name="값")
    long["값"] = long["값"].map(clean.to_number)
    # 산업 통계는 한 달 뒤 발표(마지막 달은 속보·미발표), 원료가·환율은 그달에 안다.
    lagged = ~long["지표"].str.contains("USD|환율")
    long["발표월"] = long["기준월"] + lagged.astype(int).values
    indicators = long.dropna(subset=["값"])[["지표", "기준월", "값", "발표월", "통계구분"]].reset_index(drop=True)

    T = Tables(sales=sales, price_notice=notice[["공지월", "적용월", "제품군", "변동률"]],
               supply_issue=supply[["발생월", "제품군", "출하가능비율", "내용"]],
               backlog=backlog[["기준월", "거래처코드", "제품군", "수주잔량_톤"]],
               plan=plan[["작성월", "대상월", "End Customer", "모델군", "계획수량"]],
               prod_actual=prod[["월", "End Customer", "모델군", "생산실적"]], spec=spec,
               customer_inventory=inv, indicators=indicators, memo=memo,
               customer=cust, end_customer=ecm, item=grade,
               customer_merge=_months(pd.DataFrame(MERGES), ["적용월"]))

    # ---------------------------------------------------------------- 과제 2: 영업 FCST
    try:
        fx = _find(root, "*FCST*.xlsx")
    except FileNotFoundError:
        fx = None
    if fx is not None:
        fc = io.read_excel_any(fx, "FCST이력")
        fc = _months(fc, ["작성월", "대상월"])
        fc["품목코드"] = fc["그레이드코드"].map(lambda g: old.get(g, g))
        fc["제품군"] = fc["품목코드"].map(fam)
        fc["FCST_톤"] = fc["FCST_톤"].map(clean.to_number)
        fc["차수"] = [(t - a).n for a, t in zip(fc["작성월"], fc["대상월"])]
        T["fcst"] = fc.groupby(["작성월", "대상월", "차수", "담당자", "거래처코드", "제품군"], as_index=False)["FCST_톤"].sum()
        T["sales_target"] = io.read_excel_any(fx, "판매목표")
        T["rep"] = io.read_excel_any(fx, "담당자마스터")
    T["cleaning_log"] = log.table()
    return T.coerce()


def main(argv=None):
    ap = argparse.ArgumentParser(description="모의 과제팩을 표준 테이블로 바꿔 저장")
    ap.add_argument("root", nargs="?", default="data/sample/mock_pack")
    ap.add_argument("--store", default="outputs/store.sqlite")
    a = ap.parse_args(argv)
    from kit.store import save_tables
    T = build(a.root)
    problems = T.validate()
    save_tables(T, a.store)
    print(md_table(T["cleaning_log"]))
    print()
    print(md_table(T.summary()[["테이블", "행", "기간"]]))
    print("\n검증:", "통과" if not problems else problems)
    print(f"저장: {a.store}")


if __name__ == "__main__":
    sys.exit(main())

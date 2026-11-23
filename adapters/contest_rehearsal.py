# -*- coding: utf-8 -*-
"""본선(리허설) 자료 어댑터: data/raw → 표준 테이블.

과제1 판매데이터 가공본(판매실적·마스터·스펙인·고객생산계획/실적·수주잔량·가격공지·공급이슈),
외부지표_월별.csv, 영업메모.csv, 과제2 영업FCST_이력.xlsx를 읽는다. 기준 시점 2026-10 말.
실행: python -m adapters.contest data/raw
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from kit import clean, io
from kit.core import Tables, md_table

# 거래처마스터 비고: "C007 성형3사 — 2025-07 성형1사(C005)에 흡수합병, 이후 거래 없음"
#                  영업메모 2025-06-16: "성형3사, 7월 1일부로 성형1사에 흡수합병. 발주 창구 성형1사로 일원화."
MERGES: list = [{"구코드": "C007", "신코드": "C005", "적용월": "2025-07"}]

# End Customer가 빈 행의 예측단위: 채널 뒤에 가려진 거래처는 '미상_유형'(제출 양식의 예측단위와 같음)
HIDDEN_TYPES = {"대리점", "컴파운더", "트레이더"}


def find(root: Path, pattern: str):
    hits = sorted(root.rglob(pattern))
    return hits[0] if hits else None


def _sheet(path, name, header=0):
    df = pd.read_excel(path, sheet_name=name, header=header)
    df.columns = [str(c).strip() for c in df.columns]
    return df


def build(root, log: clean.CleaningLog | None = None) -> Tables:
    root = Path(root)
    log = log or clean.CleaningLog()
    xl = find(root, "*판매데이터*.xlsx")

    item = _sheet(xl, "품목마스터")
    grade_fam = dict(zip(item["그레이드코드"].str.strip(), item["제품군"].str.strip()))
    for old, new in zip(item["구코드"], item["그레이드코드"]):  # 구코드(PC-L-1500 → PC-OP-1500)도 같은 제품군
        if isinstance(old, str) and old.strip():
            grade_fam[old.strip()] = grade_fam[new.strip()]
    cust = _sheet(xl, "거래처마스터")
    cust_type = dict(zip(cust["거래처코드"], cust["거래처유형"]))
    cust_ec = dict(zip(cust["거래처코드"], cust["주 End Customer"]))
    ec_master = _sheet(xl, "EndCustomer마스터")["End Customer"].dropna().tolist()

    # ---------------------------------------------------------------- 판매 실적(필수). 머리글은 4행
    raw = _sheet(xl, "판매실적", header=3)
    raw["원본행"] = raw.index + 5
    df = raw.copy()
    df["톤"] = clean.to_ton(df["판매량"], df["단위"])  # TON/KG 혼재 → 톤. '226,506' 같은 문자 숫자도 처리
    log.step("원본", df, f"단위 {df['단위'].value_counts().to_dict()}")
    df = df[~df.drop(columns=["원본행"]).duplicated()]
    log.step("완전 중복 제거", df)
    df["월"] = df["기준월"].map(clean.to_period)
    log.step("월 변환", df, f"형식 {clean.month_format_report(raw['기준월'])}, 실패 {int(df['월'].isna().sum())}")
    note = df["비고"].fillna("").astype(str)
    df["구분"] = np.select([note.str.contains("반품") | (df["톤"] < 0), note.str.contains("샘플")], ["반품", "샘플"], "정상")
    df["금액"] = df["매출액(백만원)"].map(clean.to_number)
    ok = df["구분"] == "정상"
    filled, n = clean.impute_qty_from_amount(df[ok], "톤", "금액", ["거래처코드", "그레이드코드"])
    df = pd.concat([filled, df[~ok]]).sort_index()
    log.step("수량 빈 행 보완(평균 단가)", df, f"{n}행")
    ec, ec_table = clean.map_to_master(df["End Customer"], ec_master)
    unmatched = ec_table[~ec_table["일치"]]
    log.step("End Customer 표기 통일", df, f"변형 {int((ec_table['원표기'] != ec_table['정식']).sum())}종, 미일치 {len(unmatched)}종")
    typ = df["거래처코드"].map(cust_type)
    blank = ec.fillna("").astype(str).str.strip() == ""
    # 빈 End Customer: 채널 거래처는 '미상_유형', 직납·부품사·사출업체는 거래처마스터의 주 End Customer
    fallback = np.where(typ.isin(HIDDEN_TYPES), "미상_" + typ.fillna(""), df["거래처코드"].map(cust_ec).fillna("미상"))
    df["End Customer"] = np.where(blank, "", ec)
    df["예측단위"] = np.where(blank, fallback, ec)
    df["제품군"] = df["제품군"].astype(str).str.strip()
    sales = df.rename(columns={"그레이드코드": "품목코드"})
    sales = sales[["월", "거래처코드", "품목코드", "제품군", "예측단위", "End Customer", "톤", "구분", "원본행", "금액"]]
    sales = sales.reset_index(drop=True)
    log.step("표준 sales(정상만)", sales[sales["구분"] == "정상"], f"반품 {int((sales['구분'] == '반품').sum())}행·샘플 {int((sales['구분'] == '샘플').sum())}행 제외")

    # ---------------------------------------------------------------- 신호 자료
    pn = _sheet(xl, "가격공지")
    price_notice = pd.DataFrame({"공지월": pn["공지월"], "적용월": pn["적용월"], "제품군": pn["제품군"].str.strip(),
                                 "변동률": pn["변동률_%"].map(clean.to_number) / 100})
    si = _sheet(xl, "공급이슈")
    supply_issue = pd.DataFrame({"발생월": si["발생월"], "제품군": si["제품군"].str.strip(),
                                 "출하가능비율": si["출하가능비율_%"].map(clean.to_number) / 100})
    bl = _sheet(xl, "수주잔량")
    backlog = pd.DataFrame({"기준월": bl["기준월"], "거래처코드": bl["거래처코드"], "제품군": bl["제품군"].str.strip(),
                            "수주잔량_톤": bl["월말수주잔량_톤"].map(clean.to_number)})
    pl = _sheet(xl, "고객생산계획")
    plan = pl.rename(columns={"계획수량_천대": "계획수량"})[["작성월", "대상월", "End Customer", "모델군", "계획수량"]]
    pa = _sheet(xl, "고객생산실적")
    prod_actual = pa.rename(columns={"기준월": "월", "생산실적_천대": "생산실적"})[["월", "End Customer", "모델군", "생산실적"]]

    # 스펙: 원단위(kg/대) × 계획(천대) = 톤. 점유율 % → 비율. 원단위·점유율 미확보 행은 모형이 건너뛴다.
    sp = _sheet(xl, "스펙인_원단위")
    sp["제품군"] = sp["그레이드코드"].str.strip().map(grade_fam)
    rows = []
    for r in sp.to_dict("records"):
        base = {"End Customer": r["End Customer"], "모델군": r["모델군"], "제품군": r["제품군"],
                "원단위": clean.to_number(r["원단위_kg대"]), "시작월": None, "종료월": None, "등록월": None}
        share = clean.to_number(r["당사점유율_추정_%"]) / 100
        g = r["그레이드코드"].strip()
        if g == "ABS-HG-0780":
            # 비고: "2026-05 신규 스펙인. 점유율은 전환 완료 후 기준" / HG-0760 비고: "2026-05~09 차세대 그레이드로 순차 전환"
            # 둘 다 ABS라 제품군 단위에서는 1.8kg×55% ≈ 1.75kg×58%로 거의 같다 → HG-0760 행 하나로 두고 이 행은 뺀다
            continue
        if r["End Customer"] == "가전B사" and g == "ABS-HG-0760":
            # 비고: "2025-05까지 약 35%. 2025-06 일부 모델이 경쟁사 소재로 전환" / 메모 2025-05-20 "6월부터 경쟁사 소재 적용 통보"
            # 원점이 2025-05 전이면 35%만 보이도록, 변경분(-10%p)을 등록월 2025-05의 별도 행으로 둔다(합 = 25%)
            rows.append({**base, "점유율": 0.35})
            rows.append({**base, "점유율": share - 0.35, "시작월": "2025-06", "등록월": "2025-05"})
            continue
        if g == "SEP-PPS-9000":
            # 비고: "2026-06 초도 납품 후 확대 중(2026-10 기준). 2026-12 신차 양산 시 60% 목표"
            rows.append({**base, "점유율": share, "시작월": "2026-06", "등록월": "2026-06"})
            rows.append({**base, "점유율": 0.60 - share, "시작월": "2026-12", "등록월": "2026-10"})
            continue
        rows.append({**base, "점유율": share})
    spec = pd.DataFrame(rows)

    fx = find(root, "*영업FCST*.xlsx")
    fcst = None
    if fx is not None:
        f = _sheet(fx, "FCST이력")
        fam = f["그레이드코드"].astype(str).str.strip().map(grade_fam)
        fcst = pd.DataFrame({"작성월": f["작성월"], "대상월": f["대상월"],
                             "차수": f["차수"].astype(str).str.extract(r"(\d+)")[0].astype(float),
                             "담당자": f["담당자"], "거래처코드": f["거래처코드"], "제품군": fam,
                             "FCST_톤": f["FCST_톤"].map(clean.to_number)})
        assert fam.notna().all(), "FCST 그레이드코드 중 품목마스터에 없는 코드가 있음"
        # 원본은 그레이드 단위 행인데 표준 fcst의 단위는 거래처×제품군이다. 그대로 두면 kit/fcst.with_actuals가
        # 제품군 실적을 그레이드 행마다 붙여 실적이 2배 가까이 부풀고(Bias -45%처럼 보임) 편향 보정이 상한(1.5)에 걸린다.
        # 근거: 영업FCST_이력 안내 시트 "거래처·그레이드별 판매 전망", 표준 판매 실적은 거래처×제품군 합계.
        n0, t0 = len(fcst), fcst["FCST_톤"].sum()
        log.step("[FCST] 원본(그레이드 단위, 앞 단계와 별개 자료)", fcst.rename(columns={"FCST_톤": "톤"}), "영업FCST_이력.xlsx")
        fcst = fcst.groupby(["작성월", "대상월", "차수", "담당자", "거래처코드", "제품군"], as_index=False, dropna=False)["FCST_톤"].sum(min_count=1)
        log.step("[FCST] 거래처×제품군 합산", fcst.rename(columns={"FCST_톤": "톤"}), f"{n0}행 → {len(fcst)}행, 합계 {t0:,.0f}톤 유지")

    mp = find(root, "*영업메모*.csv")
    memo = io.read_csv_any(mp)[["작성일", "담당자", "거래처코드", "구분", "내용"]] if mp else None

    ip = find(root, "*외부지표*.csv")
    indicators = None
    if ip is not None:
        w = io.read_csv_any(ip)
        long = w.melt(id_vars=["기준월", "통계구분"], var_name="지표", value_name="값")
        long["값"] = long["값"].map(clean.to_number)
        long = long.dropna(subset=["값"])
        long["기준월"] = long["기준월"].map(clean.to_period)
        # 발표 시차: 2026-09 '속보', 2026-10 '미발표'(기준 시점 10월 말) → 산업 통계는 기준월+1에 발표.
        # 원료가·환율은 시장 가격이라 당월에 안다. 확정치로 수정된 값을 과거 원점에 쓰는 작은 누출은 한계로 밝힌다.
        market = long["지표"].str.contains("USD톤|환율")
        long["발표월"] = np.where(market, long["기준월"], long["기준월"] + 1)
        indicators = long[["지표", "기준월", "값", "발표월"]].reset_index(drop=True)

    T = Tables(sales=sales, price_notice=price_notice, supply_issue=supply_issue, backlog=backlog, plan=plan,
               prod_actual=prod_actual, spec=spec, fcst=fcst, memo=memo, indicators=indicators,
               customer_merge=pd.DataFrame(MERGES))
    T["cleaning_log"] = log.table()
    T["ec_label_map"] = ec_table
    return T.coerce()


if __name__ == "__main__":
    T = build(sys.argv[1] if len(sys.argv) > 1 else "data/raw")
    print(md_table(T["cleaning_log"]))
    print(md_table(T.summary()[["테이블", "행", "기간"]]))
    print(md_table(T["ec_label_map"]))
    s = T.sales[T.sales["구분"] == "정상"]
    print(s.groupby("예측단위")["톤"].sum().round(0).to_string())
    print("검증:", T.validate() or "통과")

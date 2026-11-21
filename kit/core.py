# -*- coding: utf-8 -*-
"""공통 도구: 월 표기, 표준 테이블 묶음, 오차 지표.

표준 테이블(모두 선택 사항이며 sales만 필수)
  sales          월, 거래처코드, 품목코드, 제품군, 예측단위, 톤, [금액], [구분], [원본행]
  price_notice   공지월, 적용월, 제품군, 변동률      (변동률은 0.04 = +4%)
  supply_issue   발생월, 제품군, 출하가능비율        (0.85 = 평소의 85%만 출하)
  backlog        기준월, 거래처코드, 제품군, 수주잔량_톤
  plan           작성월, 대상월, End Customer, 모델군, 계획수량
  prod_actual    월, End Customer, 모델군, 생산실적
  spec           End Customer, 모델군, 제품군, 원단위, 점유율, 시작월, 종료월, [등록월: 이 정보를 알게 된 달]
  fcst           작성월, 대상월, 담당자, 거래처코드, 제품군, FCST_톤
  indicators     지표, 기준월, 값, 발표월
  memo           작성일, 담당자, 거래처코드, 구분, 내용
월 열은 모두 pandas Period('M')로 맞춘다.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

MONTH_COLS = {"월", "공지월", "적용월", "발생월", "기준월", "작성월", "대상월", "시작월", "종료월", "발표월", "등록월"}
NUMERIC_COLS = {"톤", "금액", "변동률", "출하가능비율", "수주잔량_톤", "계획수량", "생산실적", "원단위", "점유율",
                "FCST_톤", "값", "차수", "원본행"}


def P(x) -> pd.Period:
    """'2026-10', 날짜, Period 무엇이든 월 Period로 바꾼다."""
    if isinstance(x, pd.Period):
        return x.asfreq("M")
    return pd.Period(x, "M")


# 표준 테이블별로 '한 행 = 이 키 하나'여야 하는 키(sales는 거래 단위라 제외)
DUP_KEYS = {"fcst": ["작성월", "대상월", "담당자", "거래처코드", "제품군"], "backlog": ["기준월", "거래처코드", "제품군"],
            "plan": ["작성월", "대상월", "End Customer", "모델군"], "prod_actual": ["월", "End Customer", "모델군"],
            "price_notice": ["공지월", "적용월", "제품군"], "supply_issue": ["발생월", "제품군"],
            "indicators": ["지표", "기준월", "발표월"]}


class Tables(dict):
    """표준 테이블 묶음. 없는 테이블은 None을 돌려준다."""

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return self.get(name)

    def has(self, *names) -> bool:
        return all(self.get(n) is not None and len(self.get(n)) > 0 for n in names)

    def summary(self) -> pd.DataFrame:
        rows = []
        for k, v in self.items():
            if not isinstance(v, pd.DataFrame):
                continue
            span = ""
            for c in ("월", "기준월", "작성월", "발생월", "공지월"):
                if c in v.columns and len(v):
                    span = f"{v[c].min()} ~ {v[c].max()}"
                    break
            rows.append({"테이블": k, "행": len(v), "열": ", ".join(map(str, v.columns)), "기간": span})
        return pd.DataFrame(rows)

    def coerce(self) -> "Tables":
        """표준 열의 형식을 맞춘다: 월 열은 Period, 수치 열은 숫자. 엑셀·SQLite를 거친 뒤 한 번 부른다."""
        from .clean import to_number, to_period  # 순환 import 방지
        for df in self.values():
            if not isinstance(df, pd.DataFrame) or not len(df):
                continue
            for c in df.columns:
                if c in MONTH_COLS:
                    first = df[c].dropna()
                    if len(first) and not isinstance(first.iloc[0], pd.Period):
                        df[c] = df[c].map(to_period)
                elif c in NUMERIC_COLS and not pd.api.types.is_numeric_dtype(df[c]):
                    df[c] = df[c].map(to_number).astype(float)
        return self

    def validate(self) -> list[str]:
        """표준 형식에서 벗어난 점을 문장으로 돌려준다(빈 목록이면 통과)."""
        problems = []
        s = self.get("sales")
        if s is None or not len(s):
            return ["sales 테이블이 없습니다."]
        for c in ("월", "제품군", "톤"):
            if c not in s.columns:
                problems.append(f"sales에 '{c}' 열이 없습니다.")
        for name, df in self.items():
            if df is None:
                continue
            if not isinstance(df, pd.DataFrame):
                continue
            for c in df.columns:
                if c in MONTH_COLS and df[c].notna().any() and not isinstance(df[c].dropna().iloc[0], pd.Period):
                    problems.append(f"{name}.{c} 열이 월 Period가 아닙니다. T.coerce() 또는 kit.clean.to_period로 바꾸세요.")
                if c in NUMERIC_COLS and len(df) and not pd.api.types.is_numeric_dtype(df[c]):
                    problems.append(f"{name}.{c} 열이 숫자가 아닙니다. T.coerce()로 바꾸세요.")
        if "톤" in s.columns:
            ok = s if "구분" not in s.columns else s[s["구분"].fillna("정상") == "정상"]
            if ok["톤"].isna().any():
                problems.append(f"sales.톤(정상 판매)에 빈 값이 {int(ok['톤'].isna().sum())}개 있습니다.")
            if (ok["톤"] < 0).any():
                problems.append(f"sales.톤(정상 판매)에 음수가 {int((ok['톤'] < 0).sum())}개 있습니다(반품이 섞였는지 확인).")
        # 키 단위 = 원본 행 단위인가: 판매 외 자료가 더 잘게(예: 그레이드 단위) 들어오면 붙일 때 실적이 여러 번 붙는다
        for name, key in DUP_KEYS.items():
            df = self.get(name)
            if df is None or not isinstance(df, pd.DataFrame) or not len(df):
                continue
            kk = [c for c in key if c in df.columns]
            if len(kk) < 2:
                continue
            d = int(df.duplicated(kk).sum())
            if d:
                problems.append(f"{name}: 같은 키({', '.join(kk)})가 {d}행 중복돼요. 더 잘게 나뉜 원본(그레이드 등)이면 "
                                f"어댑터에서 이 키로 합산하세요(그대로 두면 실적이 여러 번 붙어요).")
        n = self.get("price_notice")
        if n is not None and len(n) and n["변동률"].abs().max() > 1:
            problems.append("price_notice.변동률이 1보다 큽니다. 4%는 0.04로 넣으세요.")
        return problems


def wape(pred, act) -> float:
    """물량 가중 오차율 = Σ|예측−실적| ÷ Σ실적."""
    pred, act = np.asarray(pred, float), np.asarray(act, float)
    return float(np.abs(pred - act).sum() / act.sum()) if act.sum() else float("nan")


def bias(pred, act) -> float:
    """편향 = Σ(예측−실적) ÷ Σ실적. 양수면 과대 예측."""
    pred, act = np.asarray(pred, float), np.asarray(act, float)
    return float((pred - act).sum() / act.sum()) if act.sum() else float("nan")


def coverage(lo, hi, act) -> float:
    """실적이 [lo, hi] 구간에 든 비율."""
    lo, hi, act = np.asarray(lo, float), np.asarray(hi, float), np.asarray(act, float)
    return float(((act >= lo) & (act <= hi)).mean()) if len(act) else float("nan")


def md_table(df: pd.DataFrame, floatfmt: str = "{:,.1f}") -> str:
    """추가 패키지 없이 DataFrame을 마크다운 표로 만든다."""
    if df is None or not len(df.columns):
        return "(빈 표)"

    def cell(v):
        if v is None or (isinstance(v, float) and np.isnan(v)):
            return ""
        if isinstance(v, (float, np.floating)):
            return floatfmt.format(v)
        return str(v).replace("|", "\\|").replace("\n", " ")

    head = "| " + " | ".join(map(str, df.columns)) + " |"
    sep = "| " + " | ".join("---" for _ in df.columns) + " |"
    body = ["| " + " | ".join(cell(v) for v in row) + " |" for row in df.itertuples(index=False)]
    return "\n".join([head, sep] + body)

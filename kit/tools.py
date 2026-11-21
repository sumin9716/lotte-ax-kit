# -*- coding: utf-8 -*-
"""Agent가 쓰는 도구. 숫자는 모두 여기서 나오고, 언어 모델은 도구 결과를 설명만 한다.

도구 이름은 영문(OpenAI 규칙), 설명과 결과는 한국어. 스키마는 OpenAI strict 모드에 맞춰
모든 인자를 required로 두고, 생략 가능한 값은 null을 허용한다.
"""
from __future__ import annotations

import ast
import json
import math
import operator
import re
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

from .models import FINAL, STEP_NOTES, STEPS, forecast_ladder
from .store import load_tables

MAX_ROWS = 60


def _nullable(t, desc, enum=None):
    s = {"type": [t, "null"], "description": desc}
    if enum:
        s["enum"] = list(enum) + [None]
    return s


def _schema(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


TOOL_SPECS = [
    {"name": "get_sales", "description": "판매 실적(정상 판매, 톤)을 월별로 조회한다. 조건을 비우면 전체 합계.",
     "parameters": _schema({
         "unit": _nullable("string", "예측 단위(예: 가전A사, 미상_대리점). 모르면 null"),
         "family": _nullable("string", "제품군(예: ABS, PC, 컴파운드). 모르면 null"),
         "start_month": _nullable("string", "시작월 YYYY-MM. 기본은 최근 12개월"),
         "end_month": _nullable("string", "종료월 YYYY-MM. 기본은 마지막 실적월")})},
    {"name": "get_forecast", "description": "확정된 예측(P10·P50·P90)과 구간폭, 전년동월·최근3개월 대비(%), 사건 표시를 조회한다.",
     "parameters": _schema({
         "unit": _nullable("string", "예측 단위. 전체면 null"),
         "family": _nullable("string", "제품군. 전체면 null"),
         "target_month": _nullable("string", "대상월 YYYY-MM. 전체면 null")})},
    {"name": "explain_forecast", "description": "한 예측값이 어떻게 만들어졌는지 단계별 기여(사다리)와 근거 자료(가격 공지, 공급 이슈, 스펙 변화, 고객 생산계획, 수주잔량)를 보여 준다.",
     "parameters": _schema({
         "unit": {"type": "string", "description": "예측 단위"},
         "family": {"type": "string", "description": "제품군"},
         "target_month": {"type": "string", "description": "대상월 YYYY-MM"}})},
    {"name": "get_validation", "description": "과거 검증 결과: 신호를 하나씩 더할 때의 오차(사다리 표, 전년동월 대비 개선폭·감소율 포함, 차수별) 또는 묶음별 오차.",
     "parameters": _schema({
         "group_by": _nullable("string", "null이면 사다리 표. 묶음별로 보려면 '예측단위', '제품군', '차수' 중 하나")})},
    {"name": "list_alerts", "description": "사람이 확인해야 할 예측(가격 공지 전후, 공급 제약, 스펙 전환, 전년 대비 급변, 넓은 구간)과 이유. 구간폭·전년동월대비(%) 포함.",
     "parameters": _schema({"limit": _nullable("integer", "최대 건수. 기본 10")})},
    {"name": "what_if", "description": "가정을 바꿔 다시 예측한다: 가격 변동 공지 추가, 고객 생산계획 증감, 공급 제약. 기준 예측과 나란히 돌려준다.",
     "parameters": _schema({
         "family": {"type": "string", "description": "영향을 받는 제품군"},
         "price_change_pct": _nullable("number", "가격 변동률(%) 예: 5는 +5%. 없으면 null"),
         "price_apply_month": _nullable("string", "가격 변동 적용월 YYYY-MM. price_change_pct와 함께"),
         "plan_change_pct": _nullable("number", "고객 생산계획 증감(%) 예: -10. 없으면 null"),
         "plan_customer": _nullable("string", "생산계획을 바꿀 End Customer. null이면 모든 고객"),
         "supply_ratio_pct": _nullable("number", "공급 제약 달의 출하 가능 비율(%) 예: 85. 없으면 null"),
         "supply_month": _nullable("string", "공급 제약 달 YYYY-MM. 못 나간 물량은 다음 달로 넘어간다")})},
    {"name": "search_memos", "description": "영업 메모를 키워드·거래처로 찾는다(최근 순).",
     "parameters": _schema({
         "keyword": _nullable("string", "찾을 낱말. 없으면 null"),
         "customer": _nullable("string", "거래처코드. 없으면 null"),
         "limit": _nullable("integer", "최대 건수. 기본 10")})},
    {"name": "query_data", "description": "표준 테이블 저장소(SQLite)에 읽기 전용 SELECT를 실행한다. 표: sales, price_notice, supply_issue, backlog, plan, prod_actual, spec, fcst, indicators, memo. 월 열은 'YYYY-MM' 문자열.",
     "parameters": _schema({"sql": {"type": "string", "description": "SELECT 문 하나"}})},
    {"name": "recommend_plan", "description": "예측 분포(P10·P50·P90)로 제품군별 월 생산 권고·안전재고·원료 구매 조정을 계산한다. 현행 계획(영업 FCST 기준)과의 차이, 편차 알림, 신호별 기여 요인, 가정을 함께 돌려준다. 생산·구매를 얼마나 바꿀지 물으면 쓴다.",
     "parameters": _schema({
         "family": _nullable("string", "제품군(ABS, PC, 컴파운드). 전체면 null"),
         "service_level_pct": _nullable("number", "서비스 수준(%) 예: 95. 기본 95"),
         "lead_time_months": _nullable("integer", "생산 리드타임(개월). 기본 1"),
         "opening_stock_t": _nullable("number", "family의 월초 재고(톤)를 알면. 모르면 null(최근 판매로 가정)")})},
    {"name": "calculate", "description": "사칙연산·비율 계산(예: (1200-1000)/1000*100). 숫자를 직접 계산하지 말고 이 도구를 쓴다.",
     "parameters": _schema({"expression": {"type": "string", "description": "계산식"}})},
]


# ------------------------------------------------------------------ 안전한 계산기
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos, ast.Mod: operator.mod}
_FUNCS = {"round": round, "abs": abs, "min": min, "max": max, "sqrt": math.sqrt, "log": math.log, "exp": math.exp}


def safe_eval(expr: str) -> float:
    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.operand))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _FUNCS and not n.keywords:
            return _FUNCS[n.func.id](*[ev(a) for a in n.args])
        raise ValueError("허용되지 않는 식입니다(숫자, + - * / ** %, round/abs/min/max/sqrt/log/exp만).")
    expr = expr.replace(",", "").replace("×", "*").replace("÷", "/")
    if len(expr) > 200:
        raise ValueError("식이 너무 깁니다.")
    return float(ev(ast.parse(expr, mode="eval")))


# ------------------------------------------------------------------ 작업 공간
def _p(x):
    return None if x in (None, "", "null") else pd.Period(str(x)[:7], "M")


def _derive(df: pd.DataFrame, pred: str = "P50") -> pd.DataFrame:
    """모델이 암산하지 않도록 자주 묻는 파생값을 미리 계산해 붙인다(구간 폭, 기준선 대비 %)."""
    d = df.copy()
    if {"P10", "P90"} <= set(d.columns):
        d["구간폭"] = (d["P90"] - d["P10"]).round(1)
    for base, name in (("전년동월", "전년동월대비(%)"), ("최근3개월평균", "최근3개월대비(%)")):
        if base in d.columns and pred in d.columns:
            b = pd.to_numeric(d[base], errors="coerce")
            d[name] = ((d[pred] / b - 1) * 100).where(b > 0).round(1)
    return d


def _ladder_gain(lad: pd.DataFrame) -> pd.DataFrame:
    """사다리 표에 '전년동월 대비 개선(%p)'과 '감소율(%)'을 전체·차수별로 붙인다."""
    d = lad.copy()
    base = d[d["단계"] == "전년동월"]
    if not len(base):
        return d
    b = base.iloc[0]
    for c in [c for c in ("WAPE", "M+1", "M+2", "M+3") if c in d.columns]:
        tag = "" if c == "WAPE" else f" {c}"
        d[f"전년동월 대비 개선{tag}(%p)"] = (b[c] - d[c]).round(1)
        if c == "WAPE" and b[c]:
            d["전년동월 대비 감소율(%)"] = ((b[c] - d[c]) / b[c] * 100).round(1)
    return d


def _records(df: pd.DataFrame, limit=MAX_ROWS) -> list[dict]:
    d = df.head(limit).copy()
    for c in d.columns:
        if d[c].dtype == object or str(d[c].dtype).startswith("period"):
            d[c] = d[c].map(lambda v: str(v) if isinstance(v, pd.Period) else v)
        elif pd.api.types.is_float_dtype(d[c]):
            d[c] = d[c].round(2)
    return json.loads(d.to_json(orient="records", force_ascii=False))


class Workspace:
    """outputs/ 파일과 저장소를 읽어 도구를 실행한다."""

    def __init__(self, out_dir="outputs"):
        self.out = Path(out_dir)
        self.store = self.out / "store.sqlite"
        self.T = load_tables(self.store)
        rd = lambda n: pd.read_csv(self.out / n, encoding="utf-8-sig") if (self.out / n).exists() else None  # noqa: E731
        self.fc, self.bt, self.ladder, self.alerts = rd("forecast.csv"), rd("backtest.csv"), rd("ladder.csv"), rd("alerts.csv")
        self.meta = json.loads((self.out / "run_meta.json").read_text(encoding="utf-8")) if (self.out / "run_meta.json").exists() else {}
        self.keys = self.meta.get("단위", ["예측단위", "제품군"])
        self.origin = pd.Period(self.meta["원점"], "M") if self.meta.get("원점") else self.T.sales["월"].max()
        self.specs = TOOL_SPECS

    # 도구 실행 진입점 ---------------------------------------------------------
    def call(self, name: str, args: dict) -> dict:
        fn = getattr(self, f"t_{name}", None)
        if fn is None:
            return {"error": f"없는 도구: {name}"}
        try:
            return fn(**(args or {}))
        except Exception as e:  # 도구 오류도 모델에 돌려줘 스스로 고치게 한다
            return {"error": f"{type(e).__name__}: {e}"}

    # 개별 도구 ------------------------------------------------------------------
    def _filter(self, df, unit=None, family=None, unit_col=None):
        unit_col = unit_col or self.keys[0]
        if unit and unit_col in df.columns:
            df = df[df[unit_col].astype(str) == unit]
        if family and "제품군" in df.columns:
            df = df[df["제품군"].astype(str) == family]
        return df

    def t_get_sales(self, unit=None, family=None, start_month=None, end_month=None):
        s = self.T.sales
        s = s[s["구분"].fillna("정상") == "정상"] if "구분" in s.columns else s
        s = self._filter(s, unit, family)
        end = _p(end_month) or s["월"].max()
        start = _p(start_month) or end - 11
        s = s[(s["월"] >= start) & (s["월"] <= end)]
        m = s.groupby("월")["톤"].sum().reset_index()
        return {"조건": {"unit": unit, "family": family, "기간": f"{start}~{end}"}, "단위": "톤",
                "월별": _records(m.assign(월=m["월"].map(str))), "합계": round(float(m["톤"].sum()), 1)}

    def t_get_forecast(self, unit=None, family=None, target_month=None):
        f = self._filter(self.fc, unit, family)
        if target_month:
            f = f[f["대상월"] == str(target_month)[:7]]
        f = _derive(f)
        cols = self.keys + ["대상월", "차수", "P10", "P50", "P90", "구간폭", "전년동월", "전년동월대비(%)",
                            "최근3개월평균", "최근3개월대비(%)", "사건"]
        cols = [c for c in cols if c in f.columns]
        return {"원점": str(self.origin), "단위": "톤", "행수": len(f), "합계_P50": round(float(f["P50"].sum()), 1),
                "예측": _records(f[cols].fillna("")),
                "읽는 법": "구간폭 = P90−P10, 대비(%) = P50÷기준선−1. 이 값들은 그대로 인용하고 다시 계산하지 않는다."}

    def t_explain_forecast(self, unit, family, target_month):
        f = self._filter(self.fc, unit, family)
        f = f[f["대상월"] == str(target_month)[:7]]
        if not len(f):
            return {"error": "해당 예측이 없습니다. get_forecast로 단위·제품군 이름을 확인하세요."}
        r = f.iloc[0]
        base = {s: round(float(r[s]), 1) for s in ("전년동월", "최근3개월평균") if s in f.columns}
        steps = [s for s in STEPS if s in f.columns and s not in base]
        ladder = []
        prev = None
        for s in steps:
            v = float(r[s])
            ladder.append({"단계": s, "값": round(v, 1), "기여": None if prev is None else round(v - prev, 1), "뜻": STEP_NOTES.get(s, "")})
            prev = v
        t, o = _p(target_month), self.origin
        ev = {}
        T = self.T
        if T.has("price_notice"):
            n = T.price_notice[(T.price_notice["제품군"] == family) & (T.price_notice["공지월"] <= o) & (T.price_notice["적용월"] >= t - 1)]
            ev["가격공지"] = _records(n.assign(공지월=n["공지월"].map(str), 적용월=n["적용월"].map(str)))
        if T.has("supply_issue"):
            si = T.supply_issue[(T.supply_issue["제품군"] == family) & (T.supply_issue["발생월"] >= o - 2) & (T.supply_issue["발생월"] <= o)]
            ev["공급이슈"] = _records(si.assign(발생월=si["발생월"].map(str)))
        if T.has("spec") and "예측단위" in self.keys:
            sp = T.spec[(T.spec["End Customer"] == unit) & (T.spec["제품군"] == family)]
            ev["스펙"] = _records(sp.assign(시작월=sp["시작월"].map(str), 종료월=sp["종료월"].map(str)).drop(columns=["근거"], errors="ignore"))
        if T.has("plan") and "예측단위" in self.keys:
            pl = T.plan[(T.plan["End Customer"] == unit) & (T.plan["작성월"] == o) & (T.plan["대상월"] == t)]
            ev["고객생산계획(원점 작성)"] = _records(pl.assign(작성월=pl["작성월"].map(str), 대상월=pl["대상월"].map(str)))
        sales = self.t_get_sales(unit, family, str(t - 12), str(t - 12))
        return {"대상": f"{unit} {family} {target_month}", "원점": str(o), "P10": round(float(r["P10"]), 1),
                "P50": round(float(r["P50"]), 1), "P90": round(float(r["P90"]), 1), "사건": r.get("사건") or "",
                "참고 기준선": base, "사다리": ladder, "전년동월_실적": sales["합계"], "근거자료": ev,
                "읽는 법": "사다리는 계절지수 예측에서 출발해 신호를 하나씩 더한 결과. '기여'가 그 신호가 바꾼 양(톤). "
                         "기준선(전년동월, 최근3개월평균)은 비교용."}

    def t_get_validation(self, group_by=None):
        if group_by is None:
            o = self.meta.get("과거검증_원점", [])
            return {"설명": "과거 여러 원점에서 그때 알던 자료로 예측해 본 오차(%). 낮을수록 좋음.",
                    "원점수": len(o), "원점": o, "사다리": _records(_ladder_gain(self.ladder)),
                    "읽는 법": "전년동월 대비 개선(%p) = 전년동월 WAPE − 그 단계 WAPE(차수별도 있음), 감소율(%) = 개선 ÷ 전년동월 WAPE.",
                    "단계 뜻": {k: v for k, v in STEP_NOTES.items() if k in set(self.ladder["단계"])}}
        from .backtest import breakdown
        bt = self.bt.copy()
        if group_by not in bt.columns:
            return {"error": f"'{group_by}' 열이 과거 검증 결과에 없습니다. 가능한 열: {list(bt.columns[:8])}"}
        b = breakdown(bt, group_by).reset_index()
        return {"묶음": group_by, "WAPE(%)": _records(b)}

    def t_list_alerts(self, limit=None):
        a = self.alerts if self.alerts is not None else pd.DataFrame()
        a = _derive(a, "예측") if len(a) else a
        rows = _records(a.fillna(""), int(limit or 10))
        return {"건수": len(a), "표시건수": len(rows), "나머지건수": len(a) - len(rows), "목록": rows,
                "읽는 법": "구간폭 = P90−P10, 전년동월대비(%) = 예측÷전년동월−1. 그대로 인용한다."}

    def t_recommend_plan(self, family=None, service_level_pct=None, lead_time_months=None, opening_stock_t=None):
        from .recommend import assumptions_from, recommend
        a = assumptions_from(service_level=None if service_level_pct is None else float(service_level_pct) / 100,
                             lead_time=None if lead_time_months is None else int(lead_time_months))
        if opening_stock_t is not None and family:
            a.opening_t = {family: float(opening_stock_t)}
        r = recommend(self.fc, self.T, self.origin, family, a)
        if "error" in r:
            return r
        if family:
            r["요인"] = {k: v for k, v in r["요인"].items() if k.startswith(family)}
        return r

    def t_what_if(self, family, price_change_pct=None, price_apply_month=None, plan_change_pct=None, plan_customer=None,
                  supply_ratio_pct=None, supply_month=None):
        from .scenario import apply_supply_cap, scenario_tables
        T2, notes = scenario_tables(self.T, self.origin, family, price_change_pct, price_apply_month, plan_change_pct, plan_customer)
        base = self.fc[self.fc["제품군"] == family][self.keys + ["대상월", "P50"]].rename(columns={"P50": "기준"})
        alt = forecast_ladder(T2, self.origin, self.keys, self.meta.get("차수", [1, 2, 3])) if notes else None
        if alt is None:
            alt = self.fc.assign(**{FINAL: self.fc["P50"]})
        alt = alt[alt["제품군"] == family].assign(대상월=lambda d: d["대상월"].map(str))[self.keys + ["대상월", FINAL]]
        if supply_ratio_pct is not None and supply_month:
            alt, note = apply_supply_cap(alt, str(supply_month)[:7], supply_ratio_pct / 100)
            notes.append(note)
        if not notes:
            return {"error": "바꿀 가정이 없습니다. price_change_pct, plan_change_pct, supply_ratio_pct 중 하나 이상을 주세요."}
        j = base.merge(alt.rename(columns={FINAL: "가정"}), on=self.keys + ["대상월"], how="outer").fillna(0.0)
        j["차이"] = j["가정"] - j["기준"]
        tot = j.groupby("대상월")[["기준", "가정", "차이"]].sum().reset_index()
        big = j.reindex(j["차이"].abs().sort_values(ascending=False).index).head(10)
        return {"가정": notes, "대상월별 합계": _records(tot), "변화가 큰 단위": _records(big),
                "주의": "가정 예측은 기준 예측과 같은 방식(사다리)으로 다시 계산한 값. 구간(P10~P90)은 다시 맞추지 않았다."}

    def t_search_memos(self, keyword=None, customer=None, limit=None):
        m = self.T.memo if self.T.has("memo") else pd.DataFrame()
        if not len(m):
            return {"건수": 0, "메모": []}
        if keyword:
            m = m[m["내용"].astype(str).str.contains(re.escape(keyword), case=False)]
        if customer:
            m = m[m["거래처코드"].astype(str) == customer]
        m = m.sort_values("작성일", ascending=False)
        cols = [c for c in ("작성일", "담당자", "거래처코드", "구분", "내용") if c in m.columns]
        return {"건수": len(m), "메모": _records(m[cols], int(limit or 10)),
                "주의": "메모는 사람의 기대·전언이다. 숫자로 쓰기 전에 과거 비슷한 메모가 실제로 맞았는지 확인할 것."}

    def t_query_data(self, sql):
        q = sql.strip().rstrip(";")
        if not re.match(r"(?is)^\s*(select|with)\b", q) or ";" in q:
            return {"error": "SELECT 문 하나만 실행할 수 있습니다."}
        with sqlite3.connect(f"file:{self.store}?mode=ro", uri=True) as con:
            df = pd.read_sql(q, con)
        return {"행수": len(df), "열": list(df.columns), "결과": _records(df), "잘림": len(df) > MAX_ROWS}

    def t_calculate(self, expression):
        return {"식": expression, "결과": safe_eval(expression)}


def tool_specs_openai() -> list[dict]:
    """OpenAI Responses API 형식."""
    return [{"type": "function", "name": t["name"], "description": t["description"], "parameters": t["parameters"], "strict": True}
            for t in TOOL_SPECS]


def tool_specs_anthropic() -> list[dict]:
    """Anthropic Messages API 형식."""
    return [{"name": t["name"], "description": t["description"], "input_schema": t["parameters"]} for t in TOOL_SPECS]

# -*- coding: utf-8 -*-
"""키트 점검: python -m pytest -q   (모의 과제팩으로 전체 파이프라인을 한 번 돌린다, 약 40초)"""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from kit import clean  # noqa: E402
from kit.agent.grounding import check  # noqa: E402
from kit.agent.loop import Agent  # noqa: E402
from kit.agent.providers import AnthropicProvider, OfflineProvider, OpenAIProvider  # noqa: E402
from kit.tools import TOOL_SPECS, Workspace, safe_eval  # noqa: E402


# ------------------------------------------------------------------ 정제 도우미
def test_to_period_variants():
    want = pd.Period("2026-03", "M")
    for v in ["2026-03", "2026/03", "2026.03", "202603", 202603, 20260315, "2026년 3월", pd.Timestamp("2026-03-09")]:
        assert clean.to_period(v) == want, v
    assert clean.to_period("abc") is pd.NaT


def test_to_number_variants():
    assert clean.to_number("1,234.5") == 1234.5
    assert clean.to_number("(300)") == -300
    assert clean.to_number("300-") == -300
    assert np.isnan(clean.to_number("-"))


def test_label_keys_group_variants():
    keys = {clean.label_key(v) for v in ["가전A사", "(주)가전A", "가전 A사", "가전A ", "가전A사 "]}
    assert len(keys) == 1


def test_safe_eval():
    assert safe_eval("(1200-1000)/1000*100") == pytest.approx(20.0)
    with pytest.raises(Exception):
        safe_eval("__import__('os')")


def test_tool_schemas_are_strict():
    for t in TOOL_SPECS:
        p = t["parameters"]
        assert p["additionalProperties"] is False
        assert set(p["required"]) == set(p["properties"]), t["name"]
        assert t["name"].isascii()


# ------------------------------------------------------------------ 전체 파이프라인(모의 과제팩)
def test_pipeline_outputs(out_dir):
    fc = pd.read_csv(out_dir / "forecast.csv")
    assert len(fc) > 0 and fc["P50"].notna().all()
    assert (fc["P10"] <= fc["P50"] + 1e-6).all() and (fc["P50"] <= fc["P90"] + 1e-6).all()
    lad = pd.read_csv(out_dir / "ladder.csv")
    w = dict(zip(lad["단계"], lad["WAPE"]))
    assert w["+수주잔량"] < w["계절지수"] < w["최근3개월평균"]  # 신호를 더할수록 좋아져야 한다(모의 자료)
    s1 = pd.read_csv(out_dir / "submission_task1.csv")
    assert list(s1.columns) == ["대상월", "예측단위", "제품군", "P10", "P50", "P90"] and s1["P50"].gt(0).all()
    s2 = pd.read_csv(out_dir / "submission_task2.csv")
    assert list(s2.columns) == ["대상월", "거래처코드", "제품군", "보정FCST", "P10", "P90"]
    assert (out_dir / "report.md").read_text(encoding="utf-8").startswith("# 실행 요약")


def test_every_tool_runs(out_dir):
    ws = Workspace(out_dir)
    calls = {"get_sales": {"unit": None, "family": "ABS", "start_month": None, "end_month": None},
             "get_forecast": {"unit": "가전A사", "family": None, "target_month": None},
             "explain_forecast": {"unit": "가전A사", "family": "ABS", "target_month": str(ws.origin + 1)},
             "get_validation": {"group_by": "제품군"}, "list_alerts": {"limit": 3},
             "what_if": {"family": "PC", "price_change_pct": 5, "price_apply_month": None, "plan_change_pct": None,
                         "plan_customer": None, "supply_ratio_pct": None, "supply_month": None},
             "search_memos": {"keyword": "인상", "customer": None, "limit": 3},
             "query_data": {"sql": "select count(*) as n from sales"}, "calculate": {"expression": "1+1"},
             "recommend_plan": {"family": "ABS", "service_level_pct": 95, "lead_time_months": 1, "opening_stock_t": None}}
    assert set(calls) == {t["name"] for t in TOOL_SPECS}
    for name, args in calls.items():
        r = ws.call(name, args)
        assert "error" not in r, (name, r)
    assert "error" in ws.call("query_data", {"sql": "delete from sales"})


# ------------------------------------------------------------------ 언어 모델 연결부(가짜 클라이언트)
class FakeOpenAI:
    """Responses API 흉내: 첫 호출에 도구를 부르고, 두 번째 호출에 답한다."""

    def __init__(self, answer_fn):
        self.calls, self.answer_fn = [], answer_fn
        self.responses = SimpleNamespace(create=self.create)

    def create(self, **kw):
        self.calls.append(kw)
        if len(self.calls) == 1:
            item = SimpleNamespace(type="function_call", name="explain_forecast", call_id="call_1",
                                   arguments=json.dumps(self.args))
            return SimpleNamespace(output=[item], output_text="")
        out = [x for x in kw["input"] if isinstance(x, dict) and x.get("type") == "function_call_output"]
        assert out and out[0]["call_id"] == "call_1"
        return SimpleNamespace(output=[SimpleNamespace(type="message")], output_text=self.answer_fn(json.loads(out[0]["output"])))


class FakeAnthropic:
    def __init__(self, answer_fn):
        self.calls, self.answer_fn = [], answer_fn
        self.messages = SimpleNamespace(create=self.create)

    def create(self, **kw):
        self.calls.append(kw)
        if len(self.calls) == 1:
            return SimpleNamespace(stop_reason="tool_use", content=[
                SimpleNamespace(type="text", text="확인해 볼게요."),
                SimpleNamespace(type="tool_use", id="toolu_1", name="get_validation", input={"group_by": None})])
        res = kw["messages"][-1]["content"][0]
        assert res["type"] == "tool_result" and res["tool_use_id"] == "toolu_1"
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=self.answer_fn(json.loads(res["content"])))])


def test_openai_provider_roundtrip(out_dir):
    ws = Workspace(out_dir)
    fake = FakeOpenAI(lambda r: f"{r['대상']} 예측은 {r['P50']:,.1f}톤이에요.")
    fake.args = {"unit": "가전A사", "family": "ABS", "target_month": str(ws.origin + 1)}
    r = Agent(ws, OpenAIProvider(model="test-model", client=fake)).ask("가전A사 ABS 다음 달 예측 근거는?")
    assert r["provider"] == "openai" and r["trace"][0]["tool"] == "explain_forecast"
    assert r["grounding"]["grounded"], r["grounding"]
    first = fake.calls[0]
    assert first["model"] == "test-model" and all(t["strict"] for t in first["tools"])


def test_anthropic_provider_roundtrip(out_dir):
    ws = Workspace(out_dir)
    fake = FakeAnthropic(lambda r: f"최종 예측의 과거 검증 오차는 {r['사다리'][-1]['WAPE']}%예요.")
    r = Agent(ws, AnthropicProvider(model="test-model", client=fake)).ask("과거 검증 오차는?")
    assert r["provider"] == "anthropic" and r["grounding"]["grounded"]
    assert fake.calls[0]["tools"][0]["input_schema"]["additionalProperties"] is False


def test_fallback_to_offline_when_provider_fails(out_dir):
    class Broken:
        name, model = "openai", "x"

        def run(self, *a, **k):
            raise ConnectionError("network down")
    r = Agent(Workspace(out_dir), Broken()).ask("과거 검증 결과 보여줘")
    assert r["provider"] == "offline" and "network down" in r["note"] and r["grounding"]["grounded"]


def test_grounding_flags_invented_numbers():
    tool = [{"P50": 2209.71, "rate": 0.04}]
    assert check("예측은 2,209.7톤, 인상률 4%", tool)["grounded"]
    assert not check("예측은 2,300톤", tool)["grounded"]


def test_grounding_ignores_yearless_dates_but_not_quantities():
    # 실제 모델 평가에서 나온 오탐: 메모 작성일 2026-10-28을 '10월 28일'로 바꿔 쓰면 28을 근거 없는 숫자로 봤다
    tool = [{"메모": [{"작성일": "2026-10-28", "내용": "인상 전 물량 확보"}], "P50": 2209.71}]
    assert check("10월 28일 메모와 14일 공지를 보면 P50은 2,209.7톤이에요", tool)["grounded"]
    assert not check("10월 28일 메모 기준 물량은 2,300톤이에요", tool)["grounded"]  # 날짜 옆 물량은 계속 검사
    assert not check("선발주가 28% 늘었어요", tool)["grounded"]  # 날짜가 아닌 28은 계속 검사
    assert check("- 10/28, C023: 인상 전 물량 확보", tool)["grounded"]  # 월/일 표기
    assert not check("비율은 28/100이에요", tool)["grounded"]  # 날짜 범위 밖 분수는 계속 검사


def test_recommend_plan_invariants(out_dir):
    from kit.recommend import Assumptions, recommend
    ws = Workspace(out_dir)
    a = Assumptions(batch_t=50.0)
    r = recommend(ws.fc, ws.T, ws.origin, None, a)
    assert r["권고"] and r["가정"]
    for x in r["권고"]:
        assert x["권고생산"] % 50 == 0 and x["권고생산"] >= 0                 # 배치 단위
        assert x["월말재고(예상)"] >= x["안전재고"] - 1e-6 or x["권고생산"] == 0  # 생산하면 안전재고 이상 남긴다
    # 현행 수요가 모델 수요와 같으면 생산 조정은 0이어야 한다(재고 효과가 조정에 섞이지 않는지)
    fc = ws.fc.copy()
    import pandas as pd
    plan = fc.groupby(["제품군", "대상월"], as_index=False)["P50"].sum()
    class T2:
        sales = ws.T.sales
        fcst = pd.DataFrame({"작성월": ws.origin, "대상월": plan["대상월"].map(lambda m: pd.Period(str(m), "M")),
                             "담당자": "x", "거래처코드": "C", "제품군": plan["제품군"], "FCST_톤": plan["P50"]})
        def has(self, *n):
            return True
    same = recommend(fc, T2(), ws.origin, None, a)
    assert all(abs(x["생산조정(권고−현행)"]) < 1e-6 for x in same["권고"])
    # 서비스 수준을 올리면 안전재고가 커진다
    hi = recommend(ws.fc, ws.T, ws.origin, "ABS", Assumptions(service_level=0.99))
    lo = recommend(ws.fc, ws.T, ws.origin, "ABS", Assumptions(service_level=0.90))
    assert hi["권고"][0]["안전재고"] > lo["권고"][0]["안전재고"]


def test_recommend_rejects_bad_inputs_and_labels_mixed_plan(out_dir):
    from kit.recommend import Assumptions, recommend
    ws = Workspace(out_dir)
    for bad in (Assumptions(service_level=1.0), Assumptions(batch_t=0), Assumptions(yield_=0), Assumptions(lead_time=0)):
        assert "error" in recommend(ws.fc, ws.T, ws.origin, "ABS", bad)
    assert "error" in ws.call("recommend_plan", {"family": "ABS", "service_level_pct": 100, "lead_time_months": None,
                                                 "opening_stock_t": None})
    # 영업 FCST를 한 달만 남기면 나머지 달은 전년동월로 대신했다고 드러나야 한다
    import copy
    T2 = copy.copy(ws.T)
    f = ws.T.fcst
    keep = f[f["대상월"] == f[f["작성월"] <= ws.origin]["대상월"].max()]
    T2["fcst"] = keep
    r = recommend(ws.fc, T2, ws.origin, "ABS", Assumptions())
    srcs = {x["현행계획_출처"] for x in r["권고"]}
    assert "영업 FCST" in srcs and any("전년동월" in s for s in srcs)
    assert any("출처가 섞임" in n for n in r["가정"])


def test_recommend_null_fcst_is_labeled_fallback(out_dir):
    import copy
    from kit.recommend import Assumptions, recommend
    ws = Workspace(out_dir)
    T2 = copy.copy(ws.T)
    f = ws.T.fcst.copy()
    m = f[f["작성월"] <= ws.origin]["대상월"].max()
    f.loc[(f["대상월"] == m) & (f["제품군"] == "ABS"), "FCST_톤"] = float("nan")
    T2["fcst"] = f
    r = recommend(ws.fc, T2, ws.origin, "ABS", Assumptions())
    row = next(x for x in r["권고"] if x["대상월"] == str(m))
    assert "전년동월" in row["현행계획_출처"] and row["현행수요"] > 0


def test_recommend_current_plan_sums_multiple_rows_per_key(out_dir):
    # 리허설에서 나온 문제: FCST가 그레이드 단위(한 거래처·제품군·월에 여러 행)면 최신 행 하나만 남겨 합계가 작아졌다
    import copy
    from kit.recommend import _current_plan
    ws = Workspace(out_dir)
    f = ws.T.fcst
    f = f[f["작성월"] <= ws.origin]
    base = _current_plan(ws.T, ws.fc, ws.origin).set_index(["제품군", "대상월"])["현행계획"]
    half = f.assign(FCST_톤=f["FCST_톤"] / 2)
    T2 = copy.copy(ws.T)
    T2["fcst"] = __import__("pandas").concat([half, half], ignore_index=True)  # 같은 키를 두 행으로 쪼갬
    split = _current_plan(T2, ws.fc, ws.origin).set_index(["제품군", "대상월"])["현행계획"]
    assert (split - base).abs().max() < 1e-6


def test_duplicate_keys_flagged_and_fcst_pre_aggregated(out_dir):
    # 리허설 함정: FCST가 그레이드 단위로 들어와 같은 거래처×제품군 키가 여러 행 → 실적이 여러 번 붙었다
    import copy
    import pandas as pd
    from kit.fcst import with_actuals
    ws = Workspace(out_dir)
    f = ws.T.fcst
    half = f.assign(FCST_톤=f["FCST_톤"] / 2)
    T2 = copy.copy(ws.T)
    T2["fcst"] = pd.concat([half, half], ignore_index=True)
    assert any("fcst: 같은 키" in p for p in T2.validate())          # 1단계에서 바로 보인다
    assert not any("같은 키" in p for p in ws.T.validate())
    a, b = with_actuals(ws.T), with_actuals(T2)                         # 붙인 뒤 실적·FCST 합계가 같아야 한다
    assert len(a) == len(b) and abs(a["실적"].sum() - b["실적"].sum()) < 1e-6
    assert abs(a["FCST_톤"].sum() - b["FCST_톤"].sum()) < 1e-6

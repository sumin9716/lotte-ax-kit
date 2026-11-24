"""축소 시점·시나리오 판별 후속 질문과 모델 도구 호출의 맥락을 검증한다."""
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from sense27 import agent_views, claude_config, tools
from sense27.agent_app import Conversation


LEAD = "발주시차 2개월"
BAND = "판정 폭을 15%로 바꾸면 지금 발주는?"
REDUCTIONS = ("그럼 언제부터 줄여야 하나요?", "언제 발주를 줄이기 시작하나요?", "축소는 언제부터?")
FITS = ("지금은 어떤 시나리오에 가장 가까운가요?", "어느 시나리오가 맞나요?", "현재 실적에 가장 부합하는 시나리오는?")
CHANGES = [{"param": "band_pct", "op": "set", "value": 15}]


def judgment(reply):
    calls = [t for t in reply["trace"] if t["tool"] == "judge_now"]
    assert len(calls) == 1
    return calls[0]


@pytest.mark.parametrize("question", REDUCTIONS)
def test_reduction_timing_uses_order_months_and_release(question):
    chat = Conversation()
    chat.ask(LEAD)
    reply = chat.ask(question)
    call = judgment(reply)
    assert call["args"] == {"lead_months": 2}
    text = reply["answer"]
    assert "축소" in text.splitlines()[0] and "2027-03" in text.splitlines()[0]
    for row in call["result"]["scenarios"]:
        assert f"| {row['label']} | {row['reduce_order_from'] or '계산 기간에 없음'} |" in text
    assert "구분할 수 없" in text and "2027-06" in text


def test_reduction_asks_for_lead_then_resumes_original_question():
    chat = Conversation()
    reply = chat.ask(REDUCTIONS[0])
    assert "발주시차가 필요" in reply["answer"] and not reply["trace"]
    reply = chat.ask("두 달")
    assert judgment(reply)["args"] == {"lead_months": 2}
    assert "축소" in reply["answer"].splitlines()[0] and "2027-03" in reply["answer"].splitlines()[0]


def test_reduction_keeps_changed_band_without_using_default_dates():
    chat = Conversation()
    chat.ask(LEAD)
    chat.ask(BAND)
    reply = chat.ask(REDUCTIONS[-1])
    assert judgment(reply)["args"] == {"lead_months": 2, "changes": CHANGES}
    assert "2027-03" not in reply["answer"]
    assert reply["answer"].count("| 계산 기간에 없음 |") == 4


@pytest.mark.parametrize("intervening", [
    "반대 근거를 보여 주세요.", "최근 시장 신호는?", "2027년 일본 내 생산은 어떻게 될까요?", "빠른 반동 시나리오를 보여 주세요.",
])
@pytest.mark.parametrize("followup", [REDUCTIONS[0], "지금 발주는?", FITS[0]])
def test_confirmed_lead_and_band_survive_intervening_questions(intervening, followup):
    chat = Conversation()
    chat.ask("발주시차가 두 달이면 지금 일본향 ABS 공급 준비를 앞당겨야 하나요?")
    chat.ask(BAND)
    chat.ask(intervening)
    reply = chat.ask(followup)
    assert judgment(reply)["args"] == {"lead_months": 2, "changes": CHANGES}
    if followup == REDUCTIONS[0]:
        assert reply["preview"].count("| 계산 기간에 없음 |") == 4
    elif followup == FITS[0]:
        assert "구분할 수 없" in reply["preview"]
    else:
        assert "발주 판정은 **유지**" in reply["answer"]


@pytest.mark.parametrize(("lead", "last_order"), [(0, "2028-01"), (1, "2027-12"), (2, "2027-11"), (3, "2027-10")])
def test_reduction_explains_average_and_cites_last_order_and_production_months(lead, last_order):
    chat = Conversation()
    chat.ask(f"발주시차 {lead}개월")
    reply = chat.ask(REDUCTIONS[0])
    assert {t["tool"] for t in reply["trace"]} <= {spec["name"] for spec in tools.TOOL_SPECS}
    rows = judgment(reply)["result"]["scenarios"]
    assert {(s["path_end"], s["reduce_checked_until"]) for s in rows} == {("2028-03", last_order)}
    text = reply["preview"]
    assert text in reply["answer"] and "3개월 평균지수가 축소 기준선 이하" in text
    assert text.count(f"생산 전망은 {rows[0]['path_end']}까지") == 1
    assert text.count(f"마지막 발주월은 {last_order}") == 1


def test_reduction_uses_each_rows_reported_bounds_without_deriving_dates():
    result = tools.judge_now(lead_months=2, changes=CHANGES)
    rows = result["scenarios"]
    for row in rows:
        row.update(path_end="2028-04", reduce_checked_until="2027-12")
    rows[1].update(path_end="2028-05", reduce_checked_until="2027-10")
    rows[2].update(path_end=None, reduce_checked_until=None)
    text = agent_views.reduction_schedule(result)
    assert "| 시나리오 | 축소 시작 발주월 | 생산 경로의 마지막 달 | 마지막으로 검사한 발주월 |" in text
    assert f"| {rows[0]['label']} | 계산 기간에 없음 | 2028-04 | 2027-12 |" in text
    assert f"| {rows[1]['label']} | 계산 기간에 없음 | 2028-05 | 2027-10 |" in text
    assert f"| {rows[2]['label']} | 계산 불가 | 확인 불가 | 확인 불가 |" in text


def test_reduction_common_path_does_not_imply_checked_order_month():
    result = tools.judge_now(lead_months=2, changes=CHANGES)
    for row in result["scenarios"]:
        row.update(path_end="2028-04", reduce_checked_until=None)
    text = agent_views.reduction_schedule(result)
    assert text.count("2028-04") == 1 and "마지막 발주월은 확인할 수 없습니다" in text
    assert "| 계산 기간에 없음 |" not in text
    result["scenarios"][0]["reduce_checked_until"] = "2027-10"
    text = agent_views.reduction_schedule(result)
    assert text.count("2028-04") == 1 and "2027-10" in text
    assert "| 시나리오 | 축소 시작 발주월 | 마지막으로 검사한 발주월 |" in text


@pytest.mark.parametrize("question", FITS)
@pytest.mark.parametrize("prior_judgment", [False, True])
def test_fit_reports_observed_axes_and_unresolved_axes(question, prior_judgment):
    chat = Conversation()
    if prior_judgment:
        chat.ask(LEAD)
        chat.ask(BAND)
    reply = chat.ask(question)
    call = judgment(reply)
    assert call["args"] == ({"lead_months": 2, "changes": CHANGES} if prior_judgment else {})
    assert "구분할 수 없" in reply["answer"].splitlines()[0]
    assert "발주시차가 필요" not in reply["answer"]
    for axis in call["result"]["axes"]:
        assert f"| {axis['label']} | {axis['status']} |" in reply["answer"]
        if axis["distinguishable_from"]:
            assert axis["distinguishable_from"] in reply["answer"]
    assert not any(t["tool"] == "compare_scenarios" for t in reply["trace"])


def tool_use(call_id, name, arguments):
    return SimpleNamespace(type="tool_use", id=call_id, name=name, input=arguments)


def model_requesting(name, arguments):
    call = tool_use("toolu_test", name, arguments)
    client = Mock()
    client.messages.create.side_effect = [
        SimpleNamespace(content=[call], stop_reason="tool_use"),
        SimpleNamespace(content=[SimpleNamespace(type="text", text="모델이 임의로 쓴 내용")], stop_reason="end_turn"),
    ]
    return client


def rejected_tool_result(reply, client):
    assert client.messages.create.call_count == reply["claude"]["round_trips"] == 1
    result, = [c["result"] for c in reply["trace"] if "error" in c["result"]]
    return result


def test_claude_returns_all_tool_results_across_message_rounds(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_MODEL", "configured-test-model")
    client = Mock()
    signals = tool_use("toolu_signals", "observed_signals", {})
    catalog = tool_use("toolu_scenarios", "list_scenarios", {})
    card = tool_use("toolu_card", "get_evidence", {"ids": ["E-JP-023"]})
    ungrounded = "근거 없는 수요 증가 999999톤"
    client.messages.create.side_effect = [
        SimpleNamespace(content=[signals, catalog], stop_reason="tool_use"),
        SimpleNamespace(content=[card], stop_reason="tool_use"),
        SimpleNamespace(content=[SimpleNamespace(type="text", text=ungrounded)],
                        stop_reason="end_turn", model="served-test-model"),
    ]
    question = "여기에서 무엇이 보입니까?"
    assert not Conversation().ask(question)["trace"]
    reply = Conversation(provider="anthropic", client=client).ask(question)
    assert reply["provider"] == "anthropic" and not reply["note"]
    assert reply["model"] == "served-test-model"
    assert ungrounded not in reply["answer"]
    assert client.messages.create.call_count == reply["claude"]["round_trips"] == 3
    assert "E-JP-023" in reply["answer"] and agent_views.CLAUDE_ADDITIONAL not in reply["answer"]
    request = client.messages.create.call_args_list[1].kwargs
    assert request["model"] == "configured-test-model"
    assert request["system"] and request["max_tokens"] > 0
    expected_tools = [
        {"name": s["name"], "description": s["description"], "input_schema": s["parameters"]}
        for s in tools.TOOL_SPECS
    ]
    expected_tools[-1]["cache_control"] = {"type": "ephemeral"}
    assert request["tools"] == expected_tools
    assert request["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert "cache_control" not in request["system"][1]
    messages = request["messages"]
    assert [m["role"] for m in messages] == ["user", "assistant", "user"]
    blocks = messages[2]["content"]
    assert [block["tool_use_id"] for block in blocks] == [signals.id, catalog.id]
    for block, call in zip(blocks, [signals, catalog]):
        assert block["type"] == "tool_result" and block["is_error"] is False
        assert json.loads(block["content"]) == tools.dispatch(call.name, call.input)
    last, = client.messages.create.call_args.kwargs["messages"][-1]["content"]
    assert last["tool_use_id"] == card.id and json.loads(last["content"]) == tools.dispatch(card.name, card.input)


def test_claude_explicit_model_overrides_configuration(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_MODEL", "configured-test-model")
    client = model_requesting("judge_now", {"lead_months": 2})
    chat = Conversation(provider="anthropic", model="session-test-model", client=client)
    reply = chat.ask(LEAD)
    assert reply["provider"] == "anthropic" and reply["model"] == "session-test-model"
    assert client.messages.create.call_args.kwargs["model"] == "session-test-model"


def test_claude_config_honors_env_over_project_file_and_pinned_default(tmp_path, monkeypatch):
    monkeypatch.setattr(claude_config, "PROJECT", tmp_path)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_MODEL", raising=False)
    assert claude_config.claude_settings() == ("", "claude-opus-5-5")
    (tmp_path / ".env").write_text("ANTHROPIC_API_KEY=file-test\nANTHROPIC_MODEL=file-model\n", encoding="utf-8")
    assert claude_config.claude_settings() == ("file-test", "file-model")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("ANTHROPIC_MODEL", "env-model")
    assert claude_config.claude_settings() == ("", "env-model")


def test_claude_error_falls_back_to_local_calculation_without_disclosing_error():
    client = Mock()
    client.messages.create.side_effect = RuntimeError("sensitive-error-marker")
    reply = Conversation(provider="anthropic", model="test", client=client).ask(LEAD)
    offline = Conversation().ask(LEAD)
    assert reply["provider"] == "offline"
    assert reply.get("model") is None and offline.get("model") is None
    assert reply["answer"] == offline["answer"] and reply["trace"] == offline["trace"]
    assert "오프라인" in reply["note"] and "sensitive-error-marker" not in str(reply)


@pytest.mark.parametrize("arguments", [{"lead_months": 2}, {}, {"changes": []}])
def test_online_judge_with_omitted_changes_returns_only_current_decision(single_round_claude, arguments):
    chat = Conversation(provider="anthropic", model="test", client=model_requesting("judge_now", {"lead_months": 2}))
    chat.ask(LEAD)
    chat.client = model_requesting("judge_now", arguments)
    reply = chat.ask(BAND)
    assert reply["provider"] == "anthropic"
    assert "발주 판정은 **유지**" in reply["answer"] and "발주 판정은 **앞당김**" not in reply["answer"]
    assert judgment(reply)["args"] == {"lead_months": 2, "changes": CHANGES}
    assert chat.client.messages.create.call_count == 1
    assert judgment(reply)["result"]["decision"]["now"] == "유지"


@pytest.mark.parametrize("tool", ["run_forecast", "what_if"])
def test_online_forecast_gets_the_same_changes_as_the_judgment(tool):
    chat = Conversation(provider="anthropic", model="test", client=model_requesting("judge_now", {"lead_months": 2}))
    chat.ask(LEAD)
    chat.client = model_requesting(tool, {"scenario_id": "B_fast_from_april"})
    reply = chat.ask(BAND)
    call, = [t for t in reply["trace"] if t["tool"] == tool]
    assert call["args"] == {"scenario_id": "B_fast_from_april", "changes": CHANGES, "lead_months": 2}
    result = call["result"].get("after", call["result"])
    assert result["band"]["pct"] == 15


@pytest.mark.parametrize("name, arguments", [
    ("compare_scenarios", {}),
    ("judge_replay", {"start": "2026-07", "end": "2026-09", "lead_months": 2}),
    ("judge_now", {"lead_months": 2, "changes": [{"param": "band_pct", "op": "set", "value": 10}]}),
])
def test_online_incompatible_or_conflicting_call_records_error_without_a_second_round(single_round_claude, name, arguments):
    chat = Conversation(provider="anthropic", model="test", client=model_requesting("judge_now", {"lead_months": 2}))
    chat.ask(LEAD)
    chat.client = model_requesting(name, arguments)
    reply = chat.ask(BAND)
    assert "발주 판정은 **유지**" in reply["answer"] and "발주 판정은 **앞당김**" not in reply["answer"]
    result = rejected_tool_result(reply, chat.client)
    assert "error" in result


def test_online_current_judgment_rejects_unrequested_past_month(single_round_claude):
    chat = Conversation(provider="anthropic", model="test", client=model_requesting("judge_now", {"as_of": "2026-07"}))
    reply = chat.ask("발주시차 두 달이면 지금 공급 준비를 앞당겨야 하나요?")
    calls = [t for t in reply["trace"] if t["tool"] == "judge_now"]
    assert [t["args"] for t in calls if "error" not in t["result"]] == [{"lead_months": 2}]
    assert "error" in rejected_tool_result(reply, chat.client)
    assert "112.7" in reply["answer"] and "104.4" not in reply["answer"]


@pytest.mark.parametrize("tool", ["run_forecast", "what_if"])
def test_online_selected_scenario_rejects_other_forecast(single_round_claude, tool):
    chat = Conversation(provider="anthropic", model="test", client=model_requesting("run_forecast", {"scenario_id": "B_fast_from_april"}))
    chat.ask("빠른 반동 시나리오를 보여 주세요.")
    chat.client = model_requesting(tool, {"scenario_id": "A_demand_holds", **({"changes": []} if tool == "what_if" else {})})
    reply = chat.ask("그 시나리오의 생산 전망은?")
    assert "95.43" in reply["answer"] and "103.06" not in reply["answer"]
    result = rejected_tool_result(reply, chat.client)
    assert "error" in result and "시나리오" in result["error"]
    assert [t["args"]["scenario_id"] for t in reply["trace"] if "scenario_id" in t["args"] and "error" not in t["result"]] == ["B_fast_from_april"]

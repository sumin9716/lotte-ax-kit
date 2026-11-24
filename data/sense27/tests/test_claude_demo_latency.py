"""실제 네트워크 없이 Claude 시연의 왕복, 전체 대기 시간, 대기 중 표시를 확인한다."""
from copy import deepcopy
from pathlib import Path
from threading import Event
from time import monotonic
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from sense27 import agent_app, claude_config
from sense27.agent_app import Conversation


QUESTIONS = (
    "발주시차가 두 달이면 지금 일본향 ABS 공급 준비를 앞당겨야 하나요?",
    "판정 폭을 15%로 바꾸면 지금 발주는?",
    "반대 근거를 보여 주세요.",
)
UNROUTED = "여기에서 무엇이 보입니까?"


def test_app_and_mocked_claude_never_open_repository_settings(single_round_claude, monkeypatch, tmp_path):
    import builtins
    import io
    from streamlit.testing.v1 import AppTest

    project = Path(__file__).resolve().parents[1]
    forbidden = {project / ".env", project.parents[1] / ".env"}
    is_file = Path.is_file
    monkeypatch.setattr(Path, "is_file", lambda path: path in forbidden or is_file(path))

    def guarded(open_file):
        def check(path, *args, **kwargs):
            if isinstance(path, (str, Path)) and Path(path).resolve() in forbidden:
                pytest.fail("테스트에서 저장소의 .env를 열었습니다.")
            return open_file(path, *args, **kwargs)
        return check

    for module in (builtins, io):
        monkeypatch.setattr(module, "open", guarded(module.open))
    assert claude_config.PROJECT == tmp_path
    assert claude_config.claude_settings() == ("", claude_config.DEFAULT_MODEL)
    app = AppTest.from_file(str(project / "ui/app.py"), default_timeout=30).run()
    app.selectbox(key="sense27_market").set_value("일본").run()
    app.selectbox(key="sense27_product").set_value("가정용 에어컨").run()
    assert not app.exception and app.selectbox(key="sense27_response_mode").value == "오프라인"
    client = Mock()
    client.messages.create.return_value = tool_reply("judge_now", {"lead_months": 2})
    reply = Conversation(provider="anthropic", client=client).ask(QUESTIONS[0])
    assert reply["provider"] == "anthropic" and client.messages.create.call_count == 1


def tool_reply(name, args):
    call = SimpleNamespace(type="tool_use", id="mock-call", name=name, input=args)
    return SimpleNamespace(content=[call], stop_reason="tool_use", model="served-model")


def test_demo_uses_one_request_per_turn_and_cacheable_static_prefix(single_round_claude, monkeypatch):
    monkeypatch.setattr(claude_config, "claude_settings", lambda: ("", "test"))
    client = Mock()
    chat = Conversation(provider="anthropic", client=client)
    offline = Conversation()
    for number, question in enumerate(QUESTIONS, 1):
        local = offline.ask(question)
        target = "search_evidence" if number == 3 else "judge_now"
        call = next(t for t in local["trace"] if t["tool"] == target)
        client.messages.create.return_value = tool_reply(target, call["args"])
        reply = chat.ask(question)
        assert client.messages.create.call_count == number
        assert reply["answer"] == local["answer"] and reply["trace"] == local["trace"]
        assert reply["provider"] == "anthropic" and reply["model"] == "served-model"
    requests = [call.kwargs for call in client.messages.create.call_args_list]
    for request in requests:
        assert request["tools"] == requests[0]["tools"]
        assert request["tools"][-1]["cache_control"] == {"type": "ephemeral"}
        assert request["system"][0] == requests[0]["system"][0]
        assert request["system"][0]["cache_control"] == {"type": "ephemeral"}
        assert "cache_control" not in request["system"][1]
    assert len({r["system"][1]["text"] for r in requests}) == len(QUESTIONS)


def test_routed_question_executes_all_first_round_calls_and_only_appends_distinct_lookups(single_round_claude, monkeypatch):
    from sense27 import agent_views

    monkeypatch.setattr(claude_config, "claude_settings", lambda: ("", "test"))
    client = Mock()
    calls = [("search_evidence", {"stance": "counter", "limit": 2}),
             ("search_evidence", {"stance": "counter", "query": "가격", "limit": 2}),
             ("observed_signals", {})]
    content = [SimpleNamespace(type="tool_use", id=f"t{i}", name=name, input=args)
               for i, (name, args) in enumerate(calls)]
    client.messages.create.return_value = SimpleNamespace(content=content, stop_reason="tool_use", model="mock")
    reply = Conversation(provider="anthropic", client=client).ask(QUESTIONS[0])
    assert client.messages.create.call_count == 1 and reply["provider"] == "anthropic"
    base = Conversation().ask(QUESTIONS[0])["answer"]
    assert reply["answer"].startswith(base + "\n\n")
    extra = reply["answer"][len(base):]
    for name, args in calls:
        entry, = [t for t in reply["trace"] if t["tool"] == name and t["args"] == args]
        assert "error" not in entry["result"]
        assert agent_views.render(name, entry["result"]) in extra


@pytest.mark.parametrize(("raw", "seconds"), [
    ("32.5", 32.5), ("180", 45), ("0", 30), ("nan", 30), ("잘못된 값", 30),
])
def test_timeout_setting(monkeypatch, raw, seconds):
    monkeypatch.setenv("SENSE27_CLAUDE_TIMEOUT_SECONDS", raw)
    assert claude_config.claude_timeout_seconds() == seconds


def test_cumulative_deadline_discards_partial_online_trace(monkeypatch):
    monkeypatch.setattr(claude_config, "claude_settings", lambda: ("", "test"))
    monkeypatch.setenv("SENSE27_CLAUDE_TIMEOUT_SECONDS", "30")
    clock = [0]
    monkeypatch.setattr(agent_app, "monotonic", lambda: clock[0])
    remaining = []

    def response(**request):
        remaining.append(request["timeout"])
        clock[0] += 20
        return tool_reply("observed_signals", {})

    client = Mock()
    client.messages.create.side_effect = response
    reply = Conversation(provider="anthropic", client=client).ask(UNROUTED)
    local = Conversation().ask(UNROUTED)
    assert remaining == [30, 10]
    assert reply["claude"] == {"round_trips": 2, "seconds": 40}
    assert reply["provider"] == "offline" and "대기 시간" in reply["note"]
    assert reply["answer"] == local["answer"] and reply["trace"] == local["trace"]


def test_connection_loss_after_new_result_keeps_offline_answer_and_sources(monkeypatch):
    monkeypatch.setattr(claude_config, "claude_settings", lambda: ("", "test"))
    client = Mock()
    client.messages.create.side_effect = [tool_reply("observed_signals", {}), ConnectionError("private")]
    reply = Conversation(provider="anthropic", client=client).ask(UNROUTED)
    local = Conversation().ask(UNROUTED)
    assert reply["provider"] == "offline" and "private" not in reply["note"]
    assert reply["answer"] == local["answer"] and not local["trace"]
    completed, = reply["trace"]
    assert completed["tool"] == "observed_signals" and completed["trace_only"]


def test_stalled_sdk_does_not_block_ui_or_change_next_turn(monkeypatch):
    monkeypatch.setattr(claude_config, "claude_settings", lambda: ("", "test"))
    monkeypatch.setenv("SENSE27_CLAUDE_TIMEOUT_SECONDS", "0.25")
    release, entered = Event(), Event()
    network_started = []
    # 실적 자료의 첫 로딩 속도와 독립적으로, 응답을 보내지 않는 SDK를 기다리는 시간을 검사한다.
    monkeypatch.setattr(agent_app, "monotonic", lambda: monotonic() - network_started[0] if network_started else 0)

    def stall(**request):
        network_started.append(monotonic())
        entered.set()
        release.wait(8)
        return tool_reply("observed_signals", {})

    client = Mock()
    client.messages.create.side_effect = stall
    chat = Conversation(provider="anthropic", client=client)
    try:
        first = chat.ask(QUESTIONS[0])
        assert entered.is_set() and monotonic() - network_started[0] < 3
        assert first["model"] is None and first["provider"] == "offline"
        pending = chat._pending_message
        assert not pending.done()
        monkeypatch.setenv("SENSE27_CLAUDE_TIMEOUT_SECONDS", "30")
        second = chat.ask(QUESTIONS[1])
        assert second["provider"] == "offline" and "**유지**" in second["answer"]
        assert first["claude"]["round_trips"] == 1 and second["claude"]["round_trips"] == 0
        assert client.messages.create.call_count == 1
        saved_turns = deepcopy((first, second, chat.history, chat.context))
    finally:
        release.set()
    pending.result(timeout=2)
    assert (first, second, chat.history, chat.context) == saved_turns
    assert chat.history[-1]["content"] == second["answer"]
    client.messages.create.side_effect = [tool_reply("search_evidence", {"stance": "counter", "limit": 30}),
                                          SimpleNamespace(content=[], stop_reason="end_turn", model="recovered")]
    third = chat.ask(QUESTIONS[2])
    assert third["provider"] == "anthropic" and third["model"] == "recovered"
    assert [t["tool"] for t in third["trace"]] == ["search_evidence"]


@pytest.mark.parametrize(("switch", "expected"), [(None, 2), ("1", 1)])
@pytest.mark.parametrize("routed", [True, False])
def test_switch_only_shortens_a_routed_question(monkeypatch, switch, expected, routed):
    if switch is not None:
        monkeypatch.setenv("SENSE27_CLAUDE_SINGLE_ROUND", switch)
    first = tool_reply("judge_now", {"lead_months": 2}) if routed else tool_reply("observed_signals", {})
    final = SimpleNamespace(content=[], stop_reason="end_turn", model="served-final")
    client = Mock()
    client.messages.create.side_effect = [first, final]
    question = QUESTIONS[0] if routed else UNROUTED
    reply = Conversation(provider="anthropic", client=client).ask(question)
    count = expected if routed else 2
    assert reply["provider"] == "anthropic"
    assert client.messages.create.call_count == reply["claude"]["round_trips"] == count
    assert reply["model"] == (first.model if count == 1 else final.model)
    if count == 2:
        block, = client.messages.create.call_args.kwargs["messages"][-1]["content"]
        assert block["tool_use_id"] == first.content[0].id and not block["is_error"]


def test_single_round_setting_in_file_and_environment_override(tmp_path, monkeypatch):
    assert not claude_config.claude_single_round()
    (tmp_path / ".env").write_text("SENSE27_CLAUDE_SINGLE_ROUND=1\n", encoding="utf-8")
    assert claude_config.claude_single_round()
    monkeypatch.setenv("SENSE27_CLAUDE_SINGLE_ROUND", "0")
    assert not claude_config.claude_single_round()

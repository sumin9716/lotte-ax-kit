"""실제 네트워크 없이 Claude 시연의 왕복, 전체 대기 시간, 대기 중 표시를 확인한다."""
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


def test_app_and_mocked_claude_never_open_repository_settings(monkeypatch, tmp_path):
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
    (tmp_path / ".env").write_text("ANTHROPIC_MODEL=app-only-test-model\n")
    client = Mock()
    client.messages.create.return_value = tool_reply("judge_now", {"lead_months": 2})
    reply = Conversation(provider="anthropic", client=client).ask(QUESTIONS[0])
    assert reply["provider"] == "anthropic" and client.messages.create.call_count == 1
    assert client.messages.create.call_args.kwargs["model"] == claude_config.DEFAULT_MODEL


def tool_reply(name, args):
    call = SimpleNamespace(type="tool_use", id="mock-call", name=name, input=args)
    return SimpleNamespace(content=[call], stop_reason="tool_use", model="served-model")


def test_demo_uses_one_request_per_turn_and_cacheable_static_prefix(monkeypatch):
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


@pytest.mark.parametrize("request_kind", ["same", "counter_limit", "signals", "signals_first"])
def test_demo_preserves_primary_screen_and_shows_measured_round_in_trace(japan_app, monkeypatch, request_kind):
    app = japan_app
    offline_bodies = []
    for q in QUESTIONS:
        app.chat_input[0].set_value(q).run()
        offline_bodies.append(app.chat_message[-1].markdown[0].value)
    clock = [0.0]
    monkeypatch.setattr(agent_app, "monotonic", lambda: clock[0])
    client = Mock()
    monkeypatch.setattr("anthropic.Anthropic", Mock(return_value=client))
    monkeypatch.setattr(claude_config, "claude_settings", lambda: ("test-only", "mock"))
    next(s for s in app.sidebar.selectbox if s.label == "응답 방식").set_value("Claude").run()

    local = Conversation()
    for i, q in enumerate(QUESTIONS):
        baseline = local.ask(q)
        name = "search_evidence" if i == 2 else "judge_now"
        args = next(t["args"] for t in baseline["trace"] if t["tool"] == name)
        if request_kind == "counter_limit":
            name, args = "search_evidence", {"stance": "counter", "query": "", "limit": 2}
        elif request_kind == "signals":
            name, args = "observed_signals", {}

        def respond(**_):
            clock[0] += 3.9
            response = tool_reply(name, args)
            if request_kind == "signals_first":
                first = SimpleNamespace(type="tool_use", id="first", name="observed_signals", input={})
                response.content.insert(0, first)
            return response

        client.messages.create.side_effect = respond
        app.chat_input[0].set_value(q).run()
        assert not app.exception and not app.error and client.messages.create.call_count == i + 1
        message = app.chat_message[-1]
        assert message.markdown[0].value == offline_bodies[i]
        comparisons = [table for table in message.dataframe if "직전 판정" in table.value.columns]
        assert bool(comparisons) == (i == 1)
        if comparisons:
            assert len(comparisons[0].value) == 6
            assert list(message).index(comparisons[0]) < list(message).index(message.markdown[0])
        assert any(w.label == "확인할 반대 근거" for w in message.selectbox) == (i == 2)
        audit = next(e for e in message.expander if e.label.startswith("도구 호출"))
        assert audit.caption[0].value == "Claude 왕복 1회 · 3.9초"
        sections = [e for e in message.expander if e.label == "추가 조회 결과와 출처"]
        if request_kind in ("signals", "signals_first"):
            section, = sections
            assert not section.proto.expanded and "제조사 판매지수" in section.markdown[0].value
        else:
            assert not sections
        if request_kind == "counter_limit":
            assert len(audit.json) == len(baseline["trace"]) + 1


def test_routed_question_executes_all_first_round_calls_and_only_appends_distinct_lookups(monkeypatch):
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
    _, extra = reply["answer"].split(f"\n\n**{agent_views.CLAUDE_ADDITIONAL}**\n\n")
    for i, (name, args) in enumerate(calls):
        entry, = [t for t in reply["trace"] if t["tool"] == name and t["args"] == args]
        assert "error" not in entry["result"]
        if i == 0:
            assert entry["trace_only"] and agent_views.render(name, entry["result"]) not in extra
        else:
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
    assert reply["answer"] == local["answer"] and reply["trace"] == local["trace"]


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
    finally:
        release.set()
    pending.result(timeout=2)
    assert chat.history[-1]["content"] == second["answer"]
    client.messages.create.side_effect = lambda **kw: tool_reply("search_evidence", {"stance": "counter", "limit": 30})
    assert chat.ask(QUESTIONS[2])["provider"] == "anthropic"


def test_progress_precedes_network_wait_and_pdf_follows_answer(world_app, monkeypatch):
    from streamlit.elements.lib.mutable_status_container import StatusContainer

    events = []
    write, update = StatusContainer.write, StatusContainer.update

    def log_write(status, value):
        events.append(value)
        return write(status, value)

    def log_update(status, **kwargs):
        events.append(kwargs["label"])
        return update(status, **kwargs)

    def create(**kwargs):
        events.append("API")
        return tool_reply("judge_now", {"lead_months": 2})

    monkeypatch.setattr(StatusContainer, "write", log_write)
    monkeypatch.setattr(StatusContainer, "update", log_update)
    client = Mock()
    client.messages.create.side_effect = create
    monkeypatch.setattr("anthropic.Anthropic", Mock(return_value=client))
    monkeypatch.setattr(claude_config, "claude_settings", lambda: ("test-only", "test-model"))
    intro = next(b for b in world_app.main if getattr(b, "key", None) == "global-intro")
    assert "공급망 분석" in intro.caption[0].value
    css = next(e.proto.body for e in world_app.get("html") if "stMainBlockContainer" in e.proto.body)
    assert ':not(:has(.st-key-global-intro))' in css
    app = world_app.selectbox(key="sense27_market").set_value("일본").run()
    app.selectbox(key="sense27_product").set_value("가정용 에어컨").run()
    app.chat_input[0].set_value(QUESTIONS[0]).run()
    assert not app.exception and not app.error
    assert events.index("도구 조회 · 공급 준비 판단") < events.index("Claude가 필요한 도구를 선택하고 있습니다.") < events.index("API")
    assert events.index("API") < events.index("Claude 요청 · 공급 준비 판단")
    assert any("Claude API · 도구 조회 완료 · served-model" in c.value for c in app.chat_message[-1].caption)
    assert not app.get("status")
    keys = [getattr(b, "key", None) for b in app.main]
    assert keys.index("answer-turn-0") < keys.index("result-actions")
    app.chat_input[0].set_value(QUESTIONS[1]).run()
    assert "**유지**" in app.chat_message[-1].markdown[0].value and not app.exception
    keys = [getattr(b, "key", None) for b in app.main]
    assert keys.index("answer-turn-1") < keys.index("result-actions")
    assert app.get("download_button")

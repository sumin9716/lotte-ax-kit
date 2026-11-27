"""품질 검사 훅(.claude/hooks/task_gate.py)의 막힌 횟수 기록: 팀(리드 세션)이 바뀌면 비운다."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("task_gate", ROOT / ".claude" / "hooks" / "task_gate.py")
gate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gate)


def test_team_key_is_shared_by_lead_and_teammates():
    teammate = {"session_id": "f7c1e093-c0d3", "teammate_name": "model-engineer", "team_name": "session-9ad2bdb7"}
    lead = {"session_id": "9ad2bdb7-8335-4401"}
    assert gate.team_key(teammate) == "session-9ad2bdb7"
    assert gate.team_key(lead) == "session-9ad2bdb7"
    # 팀 이름 없는 팀원: 팀원마다 다른 session_id로 나누면 서로 횟수를 지우므로 '모름'으로 둔다
    assert gate.team_key({"session_id": "f7c1e093-c0d3", "teammate_name": "model-engineer"}) is None


def test_counts_reset_only_when_team_changes():
    saved = {"team": "session-aaaaaaaa", "counts": {"9": 3, "idle:app-engineer": 1}}
    assert gate.counts_for(saved, "session-aaaaaaaa") == {"9": 3, "idle:app-engineer": 1}
    assert gate.counts_for(saved, "session-bbbbbbbb") == {}
    assert gate.counts_for(saved, None) == {"9": 3, "idle:app-engineer": 1}  # 팀을 모르면 비우지 않는다


def test_old_flat_state_is_dropped_once_team_is_known():
    old = {"9": 3, "11": 4}
    assert gate.counts_for(old, "session-bbbbbbbb") == {}
    assert gate.counts_for(old, None) == {"9": 3, "11": 4}


def test_save_counts_keeps_team(tmp_path, monkeypatch):
    import json

    monkeypatch.setattr(gate, "STATE", tmp_path / "gate_state.json")
    gate.save_counts({"4": 1}, "session-aaaaaaaa", {})
    saved = json.loads(gate.STATE.read_text())
    assert saved == {"team": "session-aaaaaaaa", "counts": {"4": 1}}
    gate.save_counts({"4": 2}, None, saved)  # 팀을 모르는 호출이 팀 이름을 지우지 않는다
    assert json.loads(gate.STATE.read_text()) == {"team": "session-aaaaaaaa", "counts": {"4": 2}}


def test_adapter_failure_message_is_readable(tmp_path, monkeypatch):
    """자료 없이 엉뚱한 파일만 있을 때: 파이썬 오류 꼬리가 아니라 멈춘 곳·오류·폴더의 파일·짐작되는 원인을 보여 준다."""
    import os
    import sys

    if not (ROOT / "adapters" / "contest.py").exists():
        return
    # 훅은 make setup이 만든 .venv의 파이썬으로 어댑터를 돌린다. .venv 없이 테스트할 때는 지금 파이썬을 쓴다.
    if not Path(gate.PY).exists():
        monkeypatch.setattr(gate, "PY", sys.executable)
    (tmp_path / "_probe.txt").write_text("probe\n", encoding="utf-8")
    out = "\n".join(gate.adapter_problems(os.path.relpath(tmp_path, ROOT)))
    assert "표준 테이블을 만들다가 멈췄어요" in out
    assert "멈춘 곳: adapters/contest.py" in out
    assert "_probe.txt" in out
    assert "Traceback" not in out
    if hasattr(__import__("adapters.contest", fromlist=["find"]), "find"):  # 못 찾은 파일 이름 패턴도 보여 준다
        assert "찾은 파일 이름 패턴" in out and "→ 없음" in out


def test_adapter_hint_for_common_errors():
    assert "파일이 폴더에 없을 때" in gate.adapter_hint("ValueError", "Invalid file path or buffer object type: <class 'NoneType'>")
    assert "열" in gate.adapter_hint("KeyError", "'판매량'")
    assert gate.adapter_hint("ZeroDivisionError", "division by zero") == ""


def test_wording_differs_for_idle_and_completion():
    idle = gate.wording({"hook_event_name": "TeammateIdle", "teammate_name": "app-engineer"})
    done = gate.wording({"hook_event_name": "TaskCompleted", "task_id": "4", "teammate_name": "model-engineer"})
    assert idle["before"] == "쉬러 가기 전에 고쳐 주세요" and "app-engineer" in idle["what"]
    assert "완료" not in idle["before"] + idle["retry"]
    assert done["before"] == "완료로 바꾸기 전에 고쳐 주세요" and "작업 '4'(model-engineer)" == done["what"]


def test_profiles_choose_their_own_checks(monkeypatch):
    monkeypatch.delenv("AX_TEAM_PROFILE", raising=False)
    monkeypatch.delenv("TMUX", raising=False)
    assert gate.active_profile() == "sense27"
    assert gate.checks_for("sense27") == (gate.check_raw, gate.check_sense27)
    monkeypatch.setenv("AX_TEAM_PROFILE", "legacy")
    assert gate.active_profile() == "legacy"
    assert gate.checks_for("legacy") == (gate.check_syntax, gate.check_raw, gate.check_adapter, gate.check_tests)


def test_preexisting_legacy_tmux_session_keeps_its_gate(monkeypatch):
    import subprocess

    monkeypatch.delenv("AX_TEAM_PROFILE", raising=False)
    monkeypatch.setenv("TMUX", "/tmp/socket,100,0")
    monkeypatch.setenv("TMUX_PANE", "%1")
    def get_session(cmd, **kwargs):
        assert cmd == ["tmux", "display-message", "-p", "-t", "%1", "#{session_name}"]
        return subprocess.CompletedProcess(cmd, 0, "ax-team\n")
    monkeypatch.setattr(gate.subprocess, "run", get_session)
    assert gate.active_profile() == "legacy"
    monkeypatch.setenv("AX_TEAM_PROFILE", "sense27")
    assert gate.active_profile() == "sense27"


def test_team_launch_preview_binds_prompt_and_data_to_profile():
    import subprocess

    for args, profile, folder, session, prompt in [
        ([], "sense27", "data/sense27/data", "ax-sense27", "prompts/06_팀.md"),
        (["tmux"], "sense27", "data/sense27/data", "ax-sense27", "prompts/06_팀.md"),
        (["--legacy", "tmux"], "legacy", "data/raw", "ax-team", "prompts/06_팀_모의.md"),
        (["tmux", "--legacy"], "legacy", "data/raw", "ax-team", "prompts/06_팀_모의.md"),
    ]:
        out = subprocess.check_output(["bash", "scripts/team.sh", *args, "--dry-run", "담당 시험"],
                                      cwd=ROOT, text=True)
        assert f"profile={profile}\n" in out and f"data={ROOT / folder}\n" in out
        assert f"session={session}\n" in out and f"prompt={prompt}\n" in out
        assert (ROOT / prompt).read_text().strip() in out and out.rstrip().endswith("담당 시험")


def test_sense27_fourth_failure_allows_handoff_with_warning(tmp_path):
    import io
    import sys
    from unittest.mock import patch

    warnings = tmp_path / "warnings.log"
    events = []
    with (
        patch.dict(gate.os.environ, {"AX_TEAM_PROFILE": "sense27"}),
        patch.object(gate, "ROOT", tmp_path),
        patch.object(gate, "STATE", tmp_path / "state.json"),
        patch.object(gate, "WARNLOG", warnings),
        patch.object(gate, "check_raw", return_value=[]),
        patch.object(gate, "check_sense27", return_value=["본선 검사 실패"]),
        patch.object(gate, "notify", side_effect=lambda data, result, *args: events.append(result)),
        patch.object(sys, "argv", ["task_gate.py"]),
    ):
        codes = []
        for _ in range(4):
            with patch.object(sys, "stdin", io.StringIO('{"task_id":"4","team_name":"session-sense27"}')):
                codes.append(gate.main())
    assert codes == [2, 2, 2, 0]
    assert events == ["block", "block", "last", "forced"]
    text = warnings.read_text()
    assert "마지막 차단" in text and "4번째 시도" in text and "본선 검사 실패" in text

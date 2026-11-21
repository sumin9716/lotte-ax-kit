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


def test_adapter_failure_message_is_readable(tmp_path):
    """자료 없이 엉뚱한 파일만 있을 때: 파이썬 오류 꼬리가 아니라 멈춘 곳·오류·폴더의 파일·짐작되는 원인을 보여 준다."""
    import os

    if not (ROOT / "adapters" / "contest.py").exists():
        return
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

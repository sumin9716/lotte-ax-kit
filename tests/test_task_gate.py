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

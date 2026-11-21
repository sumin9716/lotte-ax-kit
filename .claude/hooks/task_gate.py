#!/usr/bin/env python3
"""품질 검사 훅(TaskCompleted·TeammateIdle): 팀원이 작업을 '완료'로 바꾸거나 쉬러 갈 때 검사한다.

검사: ① 파이썬 문법 ② data/raw 원본 변경 ③ 어댑터(adapters/contest.py가 있고 data/raw에 자료가 있으면 표준 테이블 점검) ④ 테스트(pytest)
- 실패하면 exit 2 → 완료가 막히고 이유가 팀원에게 전달된다.
- 같은 작업이 3번 막히면 그다음 시도는 통과시킨다(무한 반복 방지). 3번째 차단 메시지는 팀원에게
  '이 경고를 리드에게 전하라'고 시키고, 경고는 .claude/gate_warnings.log에도 남긴다.
  (통과할 때의 출력은 팀원에게도 리드에게도 보이지 않아서, 막는 메시지에 실어 보낸다.)
- 막힌 횟수는 팀(리드 세션)마다 따로 센다. 새 세션에서는 작업 번호가 1부터 다시 시작하므로,
  기록에 남은 팀 이름이 지금과 다르면 횟수를 비운다(예전 세션의 같은 번호와 섞이지 않게).
- 끄기: touch .claude/gate_off  (다시 켜기: rm .claude/gate_off)
"""
import hashlib
from datetime import datetime
import json
import os
import py_compile
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / ".claude" / "gate_state.json"
MANIFEST = ROOT / ".claude" / "gate_raw.json"
PY = str(ROOT / ".venv" / "bin" / "python")
WARNLOG = ROOT / ".claude" / "gate_warnings.log"
MAX_BLOCKS = 3  # 이만큼 막은 뒤 그다음 시도는 통과


def raw_manifest() -> dict:
    out = {}
    raw = ROOT / "data" / "raw"
    for p in sorted(raw.rglob("*")):
        if p.is_file() and p.name != "README.md":
            out[str(p.relative_to(raw))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def check_syntax() -> list[str]:
    bad = []
    for d in ["kit", "adapters", "scripts"]:
        for p in (ROOT / d).rglob("*.py"):
            try:
                py_compile.compile(str(p), doraise=True)
            except py_compile.PyCompileError as e:
                bad.append(f"문법 오류: {p.relative_to(ROOT)} — {str(e.msg).strip()[:200]}")
    try:
        py_compile.compile(str(ROOT / "app.py"), doraise=True)
    except py_compile.PyCompileError as e:
        bad.append(f"문법 오류: app.py — {str(e.msg).strip()[:200]}")
    return bad


def check_raw() -> list[str]:
    now = raw_manifest()
    if not MANIFEST.exists():  # 첫 실행: 기준을 저장하고 통과
        MANIFEST.write_text(json.dumps(now, ensure_ascii=False, indent=0))
        return []
    base = json.loads(MANIFEST.read_text())
    changed = [k for k in base if now.get(k) != base[k]]
    if changed:
        return [f"data/raw 원본이 바뀌었어요(고치면 안 됨): {', '.join(changed[:5])}"]
    added = set(now) - set(base)
    if added:  # 새 원본이 들어온 것은 허용하고 기준에 더한다
        MANIFEST.write_text(json.dumps(now, ensure_ascii=False, indent=0))
    return []


def check_adapter() -> list[str]:
    if not (ROOT / "adapters" / "contest.py").exists():
        return []
    if not raw_manifest():  # data/raw에 README.md 말고 자료가 없으면(자료 받기 전·리허설 정리 후) 점검할 대상이 없다
        return []
    code =("import sys; sys.path.insert(0, '.');"
            "from adapters import contest; T = contest.build('data/raw'); p = T.validate();"
            "print('\\n'.join(map(str, p))); sys.exit(1 if p else 0)")
    r = subprocess.run([PY, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=240)
    if r.returncode != 0:
        msg = (r.stdout + r.stderr).strip().splitlines()[-8:]
        return ["어댑터 표준 테이블 점검 실패:\n  " + "\n  ".join(msg)]
    return []


def check_tests() -> list[str]:
    r = subprocess.run([PY, "-m", "pytest", "-q", "-x", "tests"], cwd=ROOT, capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        tail = r.stdout.strip().splitlines()[-12:]
        return ["테스트 실패(pytest -q -x tests):\n  " + "\n  ".join(tail)]
    return []


def team_key(d: dict) -> str | None:
    """막힌 횟수를 나눠 셀 기준(팀 = 리드 세션). 알 수 없으면 None(그때는 기록을 비우지 않는다).

    팀원의 session_id는 팀원마다 달라서 기준으로 쓰면 다른 팀원이 훅을 돌릴 때마다 횟수가 지워진다.
    그래서 리드와 팀원이 함께 받는 team_name('session-<리드 세션 앞 8자>')을 쓴다. 리드 자신의 호출처럼
    team_name이 없으면 session_id로 같은 꼴을 만든다.
    """
    if d.get("team_name"):
        return str(d["team_name"])
    if not d.get("teammate_name") and d.get("session_id"):
        return "session-" + str(d["session_id"])[:8]
    return None


def counts_for(saved: dict, key: str | None) -> dict:
    """저장된 기록에서 이번 팀의 횟수만 꺼낸다. 팀이 바뀌었으면 빈 기록으로 시작한다."""
    if "counts" in saved and isinstance(saved.get("counts"), dict):
        team, counts = saved.get("team"), dict(saved["counts"])
    else:  # 예전 꼴(작업 → 횟수): 어느 팀 것인지 모른다
        team, counts = None, {k: v for k, v in saved.items() if isinstance(v, int)}
    if key is not None and team != key:
        return {}
    return counts


def save_counts(counts: dict, key: str | None, saved: dict) -> None:
    team = key if key is not None else saved.get("team") if isinstance(saved.get("counts"), dict) else None
    STATE.write_text(json.dumps({"team": team, "counts": counts}, ensure_ascii=False))


def warn(head: str, text: str) -> None:
    """리드가 커밋 전에 볼 경고 기록. 통과(exit 0)할 때의 출력은 아무에게도 안 보여서 파일에 남긴다."""
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with WARNLOG.open("a", encoding="utf-8") as f:
        f.write(f"[{stamp}] {head}\n{text}\n\n")


def main():
    try:
        d = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        d = {}
    if (ROOT / ".claude" / "gate_off").exists():
        return 0
    os.environ.setdefault("DEVELOPER_DIR", "/Library/Developer/CommandLineTools")
    task = str(d.get("task_id") or d.get("task_subject") or f"idle:{d.get('teammate_name') or '?'}")
    who = d.get("teammate_name") or "?"

    problems = []
    for f in (check_syntax, check_raw, check_adapter, check_tests):
        try:
            problems += f()
        except subprocess.TimeoutExpired:
            problems.append(f"{f.__name__}: 시간 초과")
        if problems and f is check_syntax:
            break  # 문법이 틀리면 테스트까지 돌릴 필요 없음

    try:
        saved = json.loads(STATE.read_text()) if STATE.exists() else {}
    except ValueError:
        saved = {}
    key = team_key(d)
    state = counts_for(saved, key)
    if not problems:
        state.pop(task, None)
        save_counts(state, key, saved)
        return 0

    n = state.get(task, 0) + 1
    state[task] = n
    save_counts(state, key, saved)
    text = "\n".join(problems)
    if n > MAX_BLOCKS:
        warn(f"통과시킴: 작업 '{task}'({who})이 {MAX_BLOCKS}번 막힌 뒤 문제가 남은 채 통과했어요({n}번째 시도).", text)
        return 0
    if n == MAX_BLOCKS:
        warn(f"마지막 차단: 작업 '{task}'({who})이 {n}번 막혔어요. 다음 시도는 통과해요.", text)
        print(f"[품질 검사 {n}/{MAX_BLOCKS} · 마지막 차단] 고칠 수 있으면 고쳐 주세요. 못 고치면 아래 경고를 "
              f"리드에게 SendMessage로 그대로 전한 뒤 다시 시도하세요. 다음 시도는 문제가 남아 있어도 통과해요.\n"
              f"[리드에게 전할 경고] 작업 '{task}'({who})이 품질 검사에 {n}번 막혔고, 문제가 남은 채 통과될 거예요:\n{text}",
              file=sys.stderr)
        return 2
    print(f"[품질 검사 {n}/{MAX_BLOCKS}] 완료로 바꾸기 전에 고쳐 주세요:\n{text}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())

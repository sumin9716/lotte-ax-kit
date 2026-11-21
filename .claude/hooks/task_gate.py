#!/usr/bin/env python3
"""품질 검사 훅(TaskCompleted·TeammateIdle): 팀원이 작업을 '완료'로 바꾸거나 쉬러 갈 때 검사한다.

검사: ① 파이썬 문법 ② data/raw 원본 변경 ③ 어댑터(adapters/contest.py가 있고 data/raw에 자료가 있으면 표준 테이블 점검) ④ 테스트(pytest)
- 실패하면 exit 2 → 완료가 막히고 이유가 팀원에게 전달된다.
- 같은 작업이 3번 막히면 경고만 남기고 통과시킨다(무한 반복 방지).
- 끄기: touch .claude/gate_off  (다시 켜기: rm .claude/gate_off)
"""
import hashlib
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
MAX_BLOCKS = 3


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

    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    if not problems:
        state.pop(task, None)
        STATE.write_text(json.dumps(state, ensure_ascii=False))
        return 0

    n = state.get(task, 0) + 1
    state[task] = n
    STATE.write_text(json.dumps(state, ensure_ascii=False))
    text = "\n".join(problems)
    if n >= MAX_BLOCKS:
        print(f"[품질 검사] 작업 '{task}'({who})이 {n}번 막혀 경고만 남기고 통과시켜요. 리드가 확인하세요:\n{text}", file=sys.stderr)
        return 0
    print(f"[품질 검사 {n}/{MAX_BLOCKS - 1}] 완료로 바꾸기 전에 고쳐 주세요:\n{text}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())

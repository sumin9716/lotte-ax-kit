#!/usr/bin/env python3
"""품질 검사 훅(TaskCompleted·TeammateIdle): 팀원이 작업을 '완료'로 바꾸거나 쉬러 갈 때 검사한다.

본선은 data/raw 원본과 SENSE-27의 make check를 검사한다. --legacy 모의팀은 문법·원본·어댑터·모의 테스트를 검사한다.
- 실패하면 exit 2 → 완료가 막히고 이유가 팀원에게 전달된다.
- 같은 작업이 3번 막히면 그다음 시도는 통과시킨다(무한 반복 방지). 3번째 차단 메시지는 팀원에게
  '이 경고를 리드에게 전하라'고 시키고, 경고는 .claude/gate_warnings.log에도 남긴다.
  (통과할 때의 출력은 팀원에게도 리드에게도 보이지 않아서, 막는 메시지에 실어 보낸다.)
- 막힌 횟수는 팀(리드 세션)마다 따로 센다. 새 세션에서는 작업 번호가 1부터 다시 시작하므로,
  기록에 남은 팀 이름이 지금과 다르면 횟수를 비운다(예전 세션의 같은 번호와 섞이지 않게).
- 끄기: touch .claude/gate_off  (다시 켜기: rm .claude/gate_off)
- 결과(통과·막힘·마지막 차단·문제 남은 채 통과)는 에이전트 관제판(127.0.0.1:4820)에도 알린다. 관제판이 꺼져 있으면 그냥 넘어간다.
"""
from __future__ import annotations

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
# scripts/py와 같은 규칙: 저장소의 가상환경이 없으면 이 훅을 실행한 파이썬으로 검사한다.
_VENV_PY = ROOT / ".venv" / "bin" / "python"
PY = str(_VENV_PY) if _VENV_PY.exists() else sys.executable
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


# 어댑터를 별도 프로세스로 돌리고, 결과를 마지막 줄의 JSON 한 줄로 돌려받는다(멈춘 곳·오류·점검 문장)
ADAPTER_PROBE = r"""
import json, sys, traceback
from pathlib import Path
sys.path.insert(0, '.')
raw = sys.argv[1]
out = {"kind": "ok"}
seen = []  # 어댑터가 찾은 파일 패턴과 찾았는지([패턴, 있음]). 어댑터에 find(root, pattern)가 있을 때만 기록된다
try:
    from adapters import contest
    _find = getattr(contest, "find", None)
    if callable(_find):
        def find(root, pattern, *a, **k):
            hit = _find(root, pattern, *a, **k)
            seen.append([str(pattern), hit is not None])
            return hit
        contest.find = find
    T = contest.build(raw)
    p = [str(x) for x in T.validate()]
    if p:
        out = {"kind": "validate", "problems": p}
except BaseException as e:  # 어댑터가 멈춘 곳을 우리 코드(adapters/, kit/) 기준으로 찾는다
    root = str(Path('.').resolve())
    frames = [f for f in traceback.extract_tb(e.__traceback__) if f.filename.startswith(root) and '.venv' not in f.filename]
    own = [f for f in frames if '/adapters/' in f.filename] or frames
    where = None
    if own:
        f = own[-1]
        where = {"file": str(Path(f.filename).relative_to(root)), "line": f.lineno, "code": (f.line or '').strip()}
    out = {"kind": "error", "type": type(e).__name__, "msg": str(e)[:300], "where": where, "patterns": seen}
print("##GATE##" + json.dumps(out, ensure_ascii=False))
"""


def adapter_problems(raw_dir: str = "data/raw") -> list[str]:
    """어댑터로 표준 테이블을 만들어 보고, 안 되면 현업이 읽을 수 있는 문장으로 이유를 돌려준다."""
    r = subprocess.run([PY, "-c", ADAPTER_PROBE, raw_dir], cwd=ROOT, capture_output=True, text=True, timeout=240)
    marked = [l for l in r.stdout.splitlines() if l.startswith("##GATE##")]
    if not marked:  # 결과 줄조차 못 남기고 죽은 경우: 출력 끝부분을 그대로 보여 준다
        if r.returncode == 0:
            return []
        tail = (r.stdout + r.stderr).strip().splitlines()[-8:]
        return ["어댑터 점검을 끝까지 돌리지 못했어요. 출력 끝부분:\n  " + "\n  ".join(tail)]
    out = json.loads(marked[-1][len("##GATE##"):])
    if out["kind"] == "ok":
        return []
    if out["kind"] == "validate":
        items = "\n".join(f"  - {x}" for x in out["problems"])
        return [f"어댑터가 만든 표준 테이블이 형식에 맞지 않아요({len(out['problems'])}건). adapters/contest.py에서 고쳐 주세요:\n{items}"]
    raw = ROOT / raw_dir
    files = sorted(str(q.relative_to(raw)) for q in raw.rglob("*") if q.is_file() and q.name != "README.md")
    shown = ", ".join(files[:8]) + (f" 외 {len(files) - 8}개" if len(files) > 8 else "")
    lines = [f"어댑터(adapters/contest.py)가 {raw_dir} 자료로 표준 테이블을 만들다가 멈췄어요."]
    w = out.get("where")
    if w:
        lines.append(f"  - 멈춘 곳: {w['file']} {w['line']}행 `{w['code']}`")
    lines.append(f"  - 오류: {out['type']}: {out['msg']}")
    lines.append(f"  - {raw_dir}에 있는 파일({len(files)}개): {shown or '없음'}")
    pats = out.get("patterns") or []
    if pats:  # 못 찾은 패턴을 앞에. 멈추기 전까지 찾은 것만 나온다(뒤에서 찾을 패턴은 아직 모름)
        pats = sorted({(a, b) for a, b in pats}, key=lambda t: t[1])[:6]
        lines.append("  - 어댑터가 멈추기 전까지 찾은 파일 이름 패턴: "
                     + ", ".join(f"`{a}` → {'있음' if b else '없음'}" for a, b in pats))
    hint = adapter_hint(out["type"], out["msg"])
    if hint:
        lines.append(f"  - 짐작되는 원인: {hint}")
    return ["\n".join(lines)]


def adapter_hint(etype: str, msg: str) -> str:
    """자주 나오는 오류를 쉬운 말로 푼다(짐작이므로 '짐작되는 원인'으로만 보여 준다)."""
    if "NoneType" in msg or etype == "FileNotFoundError":
        return "어댑터가 찾는 파일이 폴더에 없을 때 나는 오류예요. 위에 '없음'으로 나온 패턴에 맞는 파일이 폴더에 있는지, 파일 이름이 바뀌지 않았는지 확인해 주세요."
    if etype == "KeyError":
        return f"어댑터가 기대한 열(또는 시트) {msg}이(가) 자료에 없어요. 열 이름이 바뀌었는지 확인해 주세요."
    if "Worksheet named" in msg:
        return "어댑터가 기대한 시트가 엑셀 파일에 없어요. 시트 이름을 확인해 주세요."
    return ""


def check_adapter() -> list[str]:
    if not (ROOT / "adapters" / "contest.py").exists():
        return []
    if not raw_manifest():  # data/raw에 README.md 말고 자료가 없으면(자료 받기 전·리허설 정리 후) 점검할 대상이 없다
        return []
    return adapter_problems("data/raw")


def check_tests() -> list[str]:
    r = subprocess.run([PY, "-m", "pytest", "-q", "-x", "tests"], cwd=ROOT, capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        tail = r.stdout.strip().splitlines()[-12:]
        return ["테스트 실패(pytest -q -x tests):\n  " + "\n  ".join(tail)]
    return []


def active_profile() -> str:
    """직접 시작한 세션은 본선, 예전 ax-team 세션은 모의 검사로 연결한다."""
    explicit = os.environ.get("AX_TEAM_PROFILE")
    if explicit:
        if explicit not in {"sense27", "legacy"}:
            raise ValueError(f"알 수 없는 팀 설정: {explicit}")
        return explicit
    pane = os.environ.get("TMUX_PANE")
    if pane and os.environ.get("TMUX"):
        try:
            session = subprocess.run(["tmux", "display-message", "-p", "-t", pane, "#{session_name}"],
                                     capture_output=True, text=True, timeout=3)
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass
        else:
            if session.returncode == 0 and session.stdout.strip() == "ax-team":
                return "legacy"
    return "sense27"


def check_sense27() -> list[str]:
    root = ROOT / "data" / "sense27"
    command = ["make", "check"]
    result = subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=300)
    if result.returncode == 0:
        return []
    tail = (result.stdout + result.stderr).strip().splitlines()[-18:]
    return ["본선 검사 실패(make -C data/sense27 check):\n  " + "\n  ".join(tail)]


def checks_for(profile: str):
    if profile == "legacy":
        return (check_syntax, check_raw, check_adapter, check_tests)
    return (check_raw, check_sense27)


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


def notify(d: dict, result: str, n: int = 0, text: str = "") -> None:
    """관제판에 검사 결과를 알린다. 실패해도 검사 결과에는 영향이 없다."""
    try:
        import urllib.request
        body = dict(d, hook_event_name="GateResult", result=result, n=n, problems=text,
                    task=str(d.get("task_subject") or d.get("task_id") or ("쉬러 가기 전 검사" if d.get("teammate_name") else "")))
        req = urllib.request.Request(os.environ.get("AGENT_MONITOR_URL", "http://127.0.0.1:4820/event"),
                                     data=json.dumps(body, ensure_ascii=False).encode(), headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=0.7).read()
    except Exception:
        pass


def warn(head: str, text: str) -> None:
    """리드가 커밋 전에 볼 경고 기록. 통과(exit 0)할 때의 출력은 아무에게도 안 보여서 파일에 남긴다."""
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with WARNLOG.open("a", encoding="utf-8") as f:
        f.write(f"[{stamp}] {head}\n{text}\n\n")


def wording(d: dict) -> dict:
    """막는 메시지에 쓸 말. 쉬러 갈 때(TeammateIdle)와 완료 처리(TaskCompleted)는 상황이 달라 문구를 나눈다."""
    who = d.get("teammate_name") or "?"
    idle = d.get("hook_event_name") == "TeammateIdle" or not (d.get("task_id") or d.get("task_subject"))
    if idle:
        return {"what": f"팀원 {who}(쉬러 가기 전 검사)", "before": "쉬러 가기 전에 고쳐 주세요",
                "retry": "다시 턴을 끝내세요", "next": "다음에 턴을 끝낼 때는"}
    task = str(d.get("task_id") or d.get("task_subject"))
    return {"what": f"작업 '{task}'({who})", "before": "완료로 바꾸기 전에 고쳐 주세요",
            "retry": "다시 완료로 바꿔 보세요", "next": "다음 시도는"}


def main():
    if sys.argv[1:] == ["--init-raw"]:
        problems = check_raw()
        if problems:
            print("\n".join(problems), file=sys.stderr)
            return 2
        return 0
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
    try:
        profile = active_profile()
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    for f in checks_for(profile):
        try:
            problems += f()
        except OSError as e:
            problems.append(f"{f.__name__}: {e}")
        except subprocess.TimeoutExpired:
            problems.append(f"{f.__name__}: 시간 초과")
        if problems and (f is check_syntax or (profile == "sense27" and f is check_raw)):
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
        notify(d, "pass")
        return 0

    n = state.get(task, 0) + 1
    state[task] = n
    save_counts(state, key, saved)
    text = "\n".join(problems)
    w = wording(d)
    if n > MAX_BLOCKS:
        warn(f"통과시킴: {w['what']}가 {MAX_BLOCKS}번 막힌 뒤 문제가 남은 채 통과했어요({n}번째 시도).", text)
        notify(d, "forced", n, text)
        return 0
    if n == MAX_BLOCKS:
        warn(f"마지막 차단: {w['what']}가 {n}번 막혔어요. {w['next']} 통과해요.", text)
        notify(d, "last", n, text)
        print(f"[품질 검사 {n}/{MAX_BLOCKS} · 마지막 차단] 고칠 수 있으면 고쳐 주세요. 못 고치면 아래 경고를 "
              f"리드에게 SendMessage로 그대로 전한 뒤 {w['retry']}. {w['next']} 문제가 남아 있어도 통과해요.\n"
              f"[리드에게 전할 경고] {w['what']}가 품질 검사에 {n}번 막혔고, 문제가 남은 채 통과될 거예요:\n{text}",
              file=sys.stderr)
        return 2
    notify(d, "block", n, text)
    print(f"[품질 검사 {n}/{MAX_BLOCKS}] {w['before']}:\n{text}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())

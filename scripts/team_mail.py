"""SENSE-27 팀에서 Claude 리드와 여섯 독립 Codex 세션의 작업을 전달한다."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time


OPENING = (
    ("전망", "forecast.py와 eval_report.md에서 G1의 2027년 전망을 재현할 입력과 검증 항목을 찾아라."),
    ("판정", "judge.py와 DECISIONS.md에서 발주시차 두 달, 판정 폭 10%·15% 결과가 갈리는 이유를 검토하라."),
    ("근거", "근거 카드와 DECISIONS.md에서 2019년 사례로 2027년 반납률을 정할 수 있는지 근거와 미확인 가정을 구분하라."),
    ("런타임", "agent_app.py와 tools.py에서 본선 시연 질문의 도구 호출 경로와 점검할 실패 지점을 확인하라."),
    ("평가", "evals/golden_questions.yaml과 docs/eval_report.md를 대조해 주요 시연 질문의 검증 범위와 빈틈을 확인하라."),
    ("발표", "docs/05_시연_발표.md에서 수치와 근거를 시연 화면으로 확인할 순서와 다음 리허설 항목을 정리하라."),
)
SLOTS = range(1, len(OPENING) + 1)


def initialize(db, kickoff):
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS peers (slot INTEGER PRIMARY KEY, thread_id TEXT UNIQUE)")
        db.execute("""CREATE TABLE IF NOT EXISTS jobs (
            id INTEGER PRIMARY KEY, slot INTEGER NOT NULL REFERENCES peers(slot),
            body TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'queued', reply TEXT
        )""")
        for slot, (_, task) in enumerate(OPENING, start=1):
            if db.execute("INSERT OR IGNORE INTO peers(slot) VALUES (?)", (slot,)).rowcount:
                first = "첫 점검은 파일을 편집하지 않고 수행한다. " + task
                if kickoff:
                    first = (f"이번 팀의 요청\n{kickoff}\n\n담당 역할에서 요청과 관련된 자료와 검증 항목을 "
                             f"찾아 리드에게 제안하라. 참고할 수 있는 기존 인계 항목은 다음과 같다.\n{first}")
                db.execute("INSERT INTO jobs(slot, body) VALUES (?, ?)", (slot, first))


def service_tier_args():
    # Pass the root's top-level TOML literal to Codex even in a new, untrusted worktree.
    # Python 3.9 ships on this Mac, so let the CLI parse the value itself.
    root = Path(os.environ.get("AX_TEAM_ROOT") or Path(__file__).resolve().parents[1])
    config = root / ".codex" / "config.toml"
    if config.is_file():
        for line in config.read_text(encoding="utf-8").splitlines():
            setting = line.partition("#")[0].strip()
            if setting.startswith("["):
                break
            key, sep, value = setting.partition("=")
            if sep and key.strip() == "service_tier":
                return ["-c", "service_tier=" + value.strip()]
    return []


def run_codex(db, slot, job):
    thread_id = db.execute("SELECT thread_id FROM peers WHERE slot=?", (slot,)).fetchone()[0]
    role = OPENING[slot - 1][0]
    prompt = (f"SENSE-27의 독립 Codex 팀원 S{slot}({role})이다. 이 세션에서 직접 작업한다. "
              "다른 에이전트를 생성하지 않는다. data/sense27/AGENTS.md와 해당 소유 경로를 따른다. "
              "리드에게 보낼 결과·변경 경로·검증 내용·남은 판단을 최종 답변에 남겨라.\n\n"
              + job["body"])
    executable = os.environ.get("AX_TEAM_CODEX_BIN") or "codex"
    with tempfile.TemporaryDirectory(prefix="sense27-reply-") as tmp, tempfile.TemporaryFile("w+") as source:
        reply_file = Path(tmp, "reply")
        source.write(prompt)
        source.seek(0)
        # Pass the same sandbox, model and feature settings on new and resumed turns.
        command = [executable, "exec", "--sandbox", "workspace-write",
                   "--disable", "multi_agent", "--disable", "multi_agent_v2",
                   "-m", "gpt-6.2-astra", "-c", 'model_reasoning_effort="xhigh"',
                   *service_tier_args(), "--json", "-o", str(reply_file)]
        if thread_id:
            command += ["resume", thread_id]
        command.append("-")
        proc = subprocess.Popen(command, stdin=source, stdout=subprocess.PIPE,
                                text=True, encoding="utf-8", errors="replace")
        error = ""
        failed = False
        try:
            for line in proc.stdout:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                kind = event.get("type")
                if kind == "thread.started":
                    reported = event.get("thread_id")
                    if not reported or (thread_id and reported != thread_id):
                        raise RuntimeError("Codex가 다른 세션을 반환했습니다.")
                    if not thread_id:
                        try:
                            with db:
                                db.execute("UPDATE peers SET thread_id=? WHERE slot=?", (reported, slot))
                        except sqlite3.IntegrityError:
                            raise RuntimeError("다른 팀원이 이미 사용하는 Codex 세션입니다.") from None
                        thread_id = reported
                elif kind in ("error", "turn.failed"):
                    failed = failed or kind == "turn.failed"
                    detail = event.get("error") or event.get("message") or kind
                    error = str(detail.get("message", detail) if isinstance(detail, dict) else detail)
            code = proc.wait()
        finally:
            proc.stdout.close()
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
        if failed or code or not thread_id or not reply_file.is_file():
            raise RuntimeError(error or f"Codex 종료 코드 {code}. 세션 ID 또는 최종 응답을 확인하세요.")
        reply = reply_file.read_text(encoding="utf-8").strip()
        if not reply:
            raise RuntimeError(error or "Codex 최종 응답이 비어 있습니다.")
        return reply


def worker(db, directory, slot):
    with (directory / f"worker-{slot}.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError(f"S{slot} 팀원이 이미 실행 중입니다.") from None
        # A restarted peer must not silently repeat edits from an interrupted turn.
        with db:
            db.execute("""UPDATE jobs SET state='failed', reply='작업이 중단되었습니다. 작업 폴더를 확인하고 재배정하세요.'
                          WHERE slot=? AND state='running'""", (slot,))
        print(f"S{slot} {OPENING[slot - 1][0]} · {Path.cwd()}", flush=True)
        while True:
            job = db.execute("SELECT * FROM jobs WHERE slot=? AND state='queued' ORDER BY id LIMIT 1",
                             (slot,)).fetchone()
            if job is None:
                time.sleep(1)
                continue
            with db:
                db.execute("UPDATE jobs SET state='running' WHERE id=?", (job["id"],))
            print(f"\n#{job['id']} · {job['body']}", flush=True)
            try:
                reply, state = run_codex(db, slot, job), "done"
            except (RuntimeError, OSError) as exc:
                reply, state = str(exc), "failed"
            except (KeyboardInterrupt, SystemExit):
                with db:
                    db.execute("""UPDATE jobs SET state='failed', reply='팀원 실행이 중단되었습니다. 작업 폴더를 확인하세요.'
                                  WHERE id=?""", (job["id"],))
                raise
            with db:
                db.execute("UPDATE jobs SET reply=?, state=? WHERE id=?", (reply, state, job["id"]))
            print(f"{state}\n{reply}", flush=True)


def display(job):
    print(f"#{job['id']} S{job['slot']} {job['state']}\n{job['body']}")
    if job["reply"]:
        print(job["reply"])


def worker_online(directory, slot):
    try:
        with (directory / f"worker-{slot}.lock").open("r") as lock:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    except FileNotFoundError:
        pass
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("init", "status", "worker", "send", "read", "wait"):
        p = sub.add_parser(name)
        if name == "init":
            p.add_argument("--task", default="", help="이번 팀에 전달된 작업 요청")
        if name in ("send", "read", "worker"):
            p.add_argument("slot", type=int, choices=SLOTS)
        if name == "send":
            p.add_argument("body", help="작업 내용 또는 표준 입력을 뜻하는 -")
        if name == "wait":
            p.add_argument("job", type=int)
            p.add_argument("--timeout", type=int, default=300, metavar="SECONDS")
    args = parser.parse_args()
    run = os.environ.get("AX_TEAM_RUN_DIR")
    if not run:
        parser.exit(1, "본선 리드 창에서 실행하거나 AX_TEAM_RUN_DIR에 해당 팀의 작업 기록 폴더를 지정하세요.\n")
    directory = Path(run)
    db_file = directory / "team.sqlite3"
    if args.command == "init":
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    elif not db_file.is_file():
        parser.exit(1, f"초기화되지 않은 본선 팀 폴더입니다. {directory}\n")
    db = sqlite3.connect(db_file, timeout=15)
    db.row_factory = sqlite3.Row
    try:
        if args.command == "init":
            initialize(db, args.task)
        elif args.command == "worker":
            worker(db, directory, args.slot)
        elif args.command == "send":
            body = sys.stdin.read() if args.body == "-" else args.body
            if not body.strip():
                raise ValueError("배정할 작업 내용을 입력하세요.")
            with db:
                row = db.execute("INSERT INTO jobs(slot, body) VALUES (?, ?)", (args.slot, body))
            print(row.lastrowid)
        elif args.command == "status":
            for slot in SLOTS:
                jobs = db.execute("SELECT state, count(*) FROM jobs WHERE slot=? GROUP BY state",
                                  (slot,)).fetchall()
                summary = " ".join(f"{state}={count}" for state, count in jobs)
                thread_id = db.execute("SELECT thread_id FROM peers WHERE slot=?", (slot,)).fetchone()[0]
                online = "online" if worker_online(directory, slot) else "offline"
                print(f"S{slot} {OPENING[slot - 1][0]}  {online}  {summary}  thread={thread_id or '-'}")
        elif args.command == "read":
            for job in db.execute("SELECT * FROM jobs WHERE slot=? ORDER BY id", (args.slot,)):
                display(job)
        else:
            deadline = time.monotonic() + args.timeout
            while True:
                job = db.execute("SELECT * FROM jobs WHERE id=?", (args.job,)).fetchone()
                if job is None:
                    raise ValueError(f"알 수 없는 작업 번호 {args.job}")
                if job["state"] in ("done", "failed"):
                    display(job)
                    return 0 if job["state"] == "done" else 1
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    display(job)
                    return 124
                time.sleep(min(remaining, 1))
    finally:
        db.close()
    return 0


def stop(signum, _frame):
    raise SystemExit(128 + signum)


if __name__ == "__main__":
    for event in (signal.SIGHUP, signal.SIGTERM):
        signal.signal(event, stop)
    try:
        sys.exit(main())
    except (ValueError, OSError, sqlite3.Error) as exc:
        sys.exit(str(exc))

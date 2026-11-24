"""Exercise the six-peer mailbox and tmux launcher without calling a model."""
from contextlib import contextmanager, ExitStack
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile

import pytest


ROOT = Path(__file__).resolve().parents[1]


def executable(path, source):
    path.write_text(source)
    path.chmod(0o755)


@contextmanager
def isolated_tmux(env):
    tmux = shutil.which("tmux")
    if not tmux:
        pytest.skip("tmux is unavailable")
    # Short paths also work on systems with a small Unix-domain socket path limit.
    with tempfile.TemporaryDirectory(prefix="ax-tmux-", dir="/tmp") as sockdir:
        endpoint = [tmux, "-f", "/dev/null", "-S", str(Path(sockdir) / "tmux")]
        probe = subprocess.run([*endpoint, "new-session", "-d", "-s", "probe", "sleep 120"],
                               env=env, capture_output=True, text=True, timeout=10)
        if probe.returncode:
            if "Operation not permitted" in probe.stderr or "Permission denied" in probe.stderr:
                pytest.skip(f"tmux socket unavailable: {probe.stderr.strip()}")
            pytest.fail(probe.stderr)
        try:
            yield endpoint
        finally:
            subprocess.run([*endpoint, "kill-server"], env=env, capture_output=True, timeout=5)


@contextmanager
def running_peer(command, cwd, env):
    with subprocess.Popen(command, cwd=cwd, env=env, stdout=subprocess.DEVNULL) as peer:
        try:
            yield
        finally:
            peer.terminate()
            try:
                peer.wait(timeout=5)
            except subprocess.TimeoutExpired:
                peer.kill()


@pytest.fixture
def team(tmp_path):
    root = tmp_path / "competition project"
    home = tmp_path / "home"
    commands = tmp_path / "bin"
    for directory in (root, home, commands):
        directory.mkdir()
    for dirname in ("scripts", "prompts", ".claude/hooks"):
        shutil.copytree(ROOT / dirname, root / dirname, symlinks=True,
                        ignore=shutil.ignore_patterns("__pycache__"))
    for filename in ("AGENTS.md", "CLAUDE.md", ".gitignore", ".claude/settings.json", "data/raw/README.md"):
        (root / filename).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / filename, root / filename)
    (root / ".codex").mkdir()
    (root / ".codex/config.toml").write_text('service_tier = "ultrafast"\n')

    executable(commands / "claude", '''#!/bin/sh
printf '%s\\n' "$@" > "$HOME/lead-args"
exec sleep 120
''')
    executable(commands / "codex", '''#!/usr/bin/env python3
import json, os, sys, uuid
from pathlib import Path

args = sys.argv[1:]
assert "exec" in args, args
request = sys.stdin.read()
if "resume" in args:
    thread = next(str(uuid.UUID(arg)) for arg in args if len(arg) == 36)
else:
    thread = str(uuid.uuid4())
call = {"args": args, "cwd": os.getcwd(), "thread": thread, "request": request}
(Path.home() / (str(uuid.uuid4()) + ".json")).write_text(json.dumps(call))
last_message = args.index("-o") if "-o" in args else args.index("--output-last-message")
Path(args[last_message + 1]).write_text(thread + " fixture reply")
print(json.dumps({"type": "thread.started", "thread_id": thread}))
print(json.dumps({"type": "turn.completed", "usage": {"input_tokens": 1, "output_tokens": 1}}))
''')
    env = {"HOME": str(home), "PATH": str(commands) + os.pathsep + os.environ["PATH"],
           "NO_ATTACH_WINDOW": "1", "GIT_CONFIG_NOSYSTEM": "1"}

    def run(*argv, **kwargs):
        result = subprocess.run(argv, cwd=root, env=env, capture_output=True, text=True,
                                timeout=35, **kwargs)
        assert result.returncode == 0, result.stderr + result.stdout
        return result.stdout

    run("git", "init", "-b", "main")
    run("git", "add", ".")
    run("git", "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid", "commit", "-qm", "fixture")
    return root, commands, home, env, run


@pytest.mark.parametrize("through_tmux", [False, True], ids=["mailbox", "launcher"])
def test_contest_team_starts_six_independent_conversations_and_resumes(team, through_tmux):
    root, commands, home, env, run = team
    launch = ["bash", "scripts/team.sh"]
    mailbox = [sys.executable, str(root / "scripts/team_mail.py")]
    with ExitStack() as stack:
        if through_tmux:
            endpoint = stack.enter_context(isolated_tmux(env))
            executable(commands / "tmux", "#!/bin/sh\nexec " + shlex.join(endpoint) + ' "$@"\n')
            preview = run(*launch, "--dry-run").splitlines()
            assert {"profile=sense27", "claude_leads=1", "codex_peers=6", "subagents=0"} <= set(preview)
            assert not list(root.parent.glob("competition project-codex*"))
            assert "legacy" in run(*launch, "--legacy", "--dry-run")
            run(*launch, "integration fixture")
            run_dir, = (root / "outputs/sense27/team").iterdir()
            windows = run("tmux", "list-windows", "-t", "=ax-sense27", "-F", "#{window_name}").splitlines()
            assert sorted(windows) == sorted(["lead", *(f"codex-{i}" for i in range(1, 7))])
        else:
            run("bash", "scripts/worktree.sh", "create")
            run_dir = root.parent / "mailbox-only"
        env.update(AX_TEAM_RUN_DIR=str(run_dir), AX_TEAM_ROOT=str(root), AX_TEAM_CODEX_BIN=str(commands / "codex"))
        if not through_tmux:
            run(*mailbox, "init", "--task", "integration fixture")
            for index in range(1, 7):
                cwd = run("bash", "scripts/worktree.sh", "path", str(index)).strip()
                stack.enter_context(running_peer([*mailbox, "worker", str(index)], cwd, env))
        for job_id in range(1, 7):
            assert "fixture reply" in run(*mailbox, "wait", str(job_id), "--timeout", "15")
        calls = [json.loads(f.read_text()) for f in home.glob("*.json")]
        assert len(calls) == len({c["thread"] for c in calls}) == len({c["cwd"] for c in calls}) == 6
        for call in calls:
            args = call["args"]
            assert "resume" not in args and "integration fixture" in call["request"]
            disabled = {value for flag, value in zip(args, args[1:]) if flag == "--disable"}
            assert {"multi_agent", "multi_agent_v2"} <= disabled
            assert 'service_tier="ultrafast"' in args
        if through_tmux:
            lead_args = (home / "lead-args").read_text().splitlines()
            assert {"TeamCreate", "Agent"} <= set(lead_args[lead_args.index("--disallowedTools") + 1].split(","))
            assert "integration fixture" in lead_args
            run(*launch, "tmux")
            assert list((root / "outputs/sense27/team").iterdir()) == [run_dir]
        expected_cwd = Path(run("bash", "scripts/worktree.sh", "path", "3").strip())
        old_call, = [c for c in calls if Path(c["cwd"]).resolve() == expected_cwd.resolve()]
        team_config = root / ".codex/config.toml"
        team_config.write_text(team_config.read_text().replace('"ultrafast"', '"fast"'))
        question = "후속 작업\nwith spaces and literal $(false)"
        job_id = run(*mailbox, "send", "3", "-", input=question).strip()
        result = run(*mailbox, "wait", job_id, "--timeout", "15")
        assert old_call["thread"] in result
        calls = [json.loads(f.read_text()) for f in home.glob("*.json")]
        resumed, = [c for c in calls if "resume" in c["args"]]
        assert resumed["thread"] == old_call["thread"] and question in resumed["request"]
        assert 'service_tier="fast"' in resumed["args"]
        assert len(calls) == 7
        if through_tmux:
            run("tmux", "kill-window", "-t", "=ax-sense27:=codex-6")
            partial = subprocess.run(launch, cwd=root, env=env, capture_output=True, text=True, timeout=10)
            assert partial.returncode and "codex-6" in partial.stderr
            run("tmux", "rename-session", "-t", "=ax-sense27", "preserved")
            wrapper = commands / "tmux"
            fail_fourth = 'case " $* " in *" new-window "*" -n codex-4 "*) exit 76 ;; esac\n'
            wrapper.write_text(wrapper.read_text().replace("#!/bin/sh\n", "#!/bin/sh\n" + fail_fourth))
            failed = subprocess.run(launch, cwd=root, env=env, capture_output=True, text=True, timeout=20)
            assert failed.returncode == 76, failed.stderr + failed.stdout
            run("tmux", "has-session", "-t", "=preserved")
            cleaned = subprocess.run(["tmux", "has-session", "-t", "=ax-sense27"], env=env, capture_output=True)
            assert cleaned.returncode != 0
        assert old_call["thread"] in run(*mailbox, "read", "3")

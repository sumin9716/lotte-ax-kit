"""Check integration of independent Codex worktrees in a disposable Git repository."""
import os
from pathlib import Path
import shutil
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[1]
TEAM = ("bash", "scripts/worktree.sh")


def run(cwd, *args, ok=True):
    env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_AUTHOR_NAME="Test", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Test", GIT_COMMITTER_EMAIL="test@example.invalid")
    result = subprocess.run(args, cwd=cwd, env=env, text=True, stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=30)
    output = result.stdout + result.stderr
    assert (result.returncode == 0) == ok, f"{args} exited {result.returncode}\n{output}"
    return output


def git(cwd, *args):
    return run(cwd, "git", *args).strip()


@pytest.fixture
def team(tmp_path):
    main = tmp_path / "project with spaces"
    main.mkdir()
    shutil.copytree(ROOT / "scripts", main / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
    (main / ".gitignore").write_text("/outputs/\n")
    (main / "shared.txt").write_text("".join(f"line {i}\n" for i in range(30)))
    project = main / "data/sense27"
    project.mkdir(parents=True)
    (project / "Makefile").write_text("check:\n\t@true\n")
    (main / "Makefile").write_text("sense-check sense-verify:\n\t@true\n")
    git(main, "init", "-b", "main")
    git(main, "add", ".")
    git(main, "commit", "-qm", "base")
    run(main, *TEAM, "create")
    first, second = (Path(run(main, *TEAM, "path", str(i)).strip()) for i in (1, 2))
    return main, first, second


def edit_line(directory, line, text):
    shared = directory / "shared.txt"
    lines = shared.read_text().splitlines(keepends=True)
    lines[line] = text + "\n"
    shared.write_text("".join(lines))
    git(directory, "commit", "-qam", text)
    return git(directory, "rev-parse", "HEAD")


def test_preflight_and_merge_nonoverlapping_changes_on_current_main(team):
    main, first, second = team
    one = edit_line(first, 0, "forecast")
    two = edit_line(second, 29, "judge")
    baseline = edit_line(main, 14, "lead update")
    initial_listing = git(main, "worktree", "list", "--porcelain")
    run(main, *TEAM, "check-merge", "1", "2")
    assert git(main, "worktree", "list", "--porcelain") == initial_listing
    assert git(main, "status", "--porcelain") == ""

    run(main, *TEAM, "merge", "1", "2")
    for commit in (baseline, one, two):
        git(main, "merge-base", "--is-ancestor", commit, "HEAD")
    lines = (main / "shared.txt").read_text().splitlines()
    assert (lines[0], lines[14], lines[29]) == ("forecast", "lead update", "judge")
    assert git(first, "rev-parse", "HEAD") == one and git(second, "rev-parse", "HEAD") == two
    integrated = git(main, "rev-parse", "HEAD")
    run(main, *TEAM, "merge", "1", "2")
    assert git(main, "rev-parse", "HEAD") == integrated


def test_conflict_stops_entire_batch_and_reports_path(team):
    main, first, second = team
    edit_line(first, 4, "forecast")
    edit_line(second, 4, "judge")
    before = git(main, "worktree", "list", "--porcelain")
    for action in ("check-merge", "merge"):
        assert "shared.txt" in run(main, *TEAM, action, "1", "2", ok=False)
        assert git(main, "worktree", "list", "--porcelain") == before
        for folder, expected in [(main, "line 4"), (first, "forecast"), (second, "judge")]:
            assert git(folder, "status", "--porcelain") == ""
            assert (folder / "shared.txt").read_text().splitlines()[4] == expected


@pytest.mark.parametrize("dirty_slot", ["main", "codex"])
def test_uncommitted_work_survives_refused_integration(team, dirty_slot):
    main, first, _ = team
    edit_line(first, 1, "ready change")
    dirty = main if dirty_slot == "main" else first
    draft = dirty / "draft.txt"
    draft.write_text("staged\n")
    git(dirty, "add", "draft.txt")
    draft.write_text("newer unstaged edit\n")
    before = git(main, "worktree", "list", "--porcelain")
    run(main, *TEAM, "merge", "1", ok=False)
    assert git(main, "worktree", "list", "--porcelain") == before
    assert git(dirty, "show", ":draft.txt") == "staged"
    assert draft.read_text() == "newer unstaged edit\n"


def test_pending_cherry_pick_with_clean_index_survives(team):
    main, first, _ = team
    edit_line(first, 1, "ready change")
    head = edit_line(main, 26, "already applied on main")
    run(main, "git", "cherry-pick", head, ok=False)
    assert git(main, "status", "--porcelain") == ""
    run(main, *TEAM, "merge", "1", ok=False)
    assert git(main, "rev-parse", "CHERRY_PICK_HEAD") == head == git(main, "rev-parse", "HEAD")


def test_project_check_runs_against_the_merged_candidate(team):
    main, first, _ = team
    (main / "Makefile").write_text("sense-verify:\n\t@! grep -qx 'invalid result' shared.txt\n")
    git(main, "commit", "-qam", "check candidate contents")
    edit_line(first, 1, "invalid result")
    before = git(main, "worktree", "list", "--porcelain")
    run(main, *TEAM, "check-merge", "1")
    run(main, *TEAM, "merge", "1", ok=False)
    assert git(main, "worktree", "list", "--porcelain") == before
    assert git(main, "status", "--porcelain") == ""


def test_peer_commit_during_project_check_blocks_publication(team, monkeypatch):
    main, first, _ = team
    monkeypatch.setenv("MOVING_PEER", str(first))
    (main / "Makefile").write_text('sense-verify:\n\t@git -C "$$MOVING_PEER" commit -q --allow-empty -m newer\n')
    git(main, "commit", "-qam", "simulate concurrent worker")
    original_main = git(main, "rev-parse", "HEAD")
    first_tip = edit_line(first, 2, "ready before validation")
    run(main, *TEAM, "merge", "1", ok=False)
    assert git(first, "rev-parse", "HEAD^") == first_tip
    assert git(main, "rev-parse", "HEAD") == original_main
    assert git(main, "status", "--porcelain") == ""

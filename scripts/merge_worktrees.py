"""worktree.sh에서 선택한 팀원의 커밋을 임시 작업 폴더에 합쳐 검증한다."""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def git(folder, *args):
    return subprocess.check_output(["git", "-C", str(folder), *args], text=True).strip()


def snapshot(folder, branch):
    if git(folder, "symbolic-ref", "--short", "HEAD") != branch:
        raise ValueError(f"{folder}에서 {branch} 브랜치가 체크아웃되어야 해요.")
    gitdir = Path(git(folder, "rev-parse", "--absolute-git-dir"))
    for marker in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge",
                   "rebase-apply", "sequencer", "BISECT_START", "index.lock"):
        if (gitdir / marker).exists():
            raise ValueError(f"{branch}에서 진행 중인 Git 작업({marker})을 먼저 확인해 주세요.")
    changes = git(folder, "status", "--porcelain")
    if changes:
        raise ValueError(f"{branch}에 커밋하지 않은 변경이 있어요.\n{changes}")
    return git(folder, "rev-parse", "HEAD")


@contextmanager
def temporary_checkout(main, base):
    with tempfile.TemporaryDirectory(prefix="sense27-merge-") as directory:
        candidate = Path(directory) / "candidate"
        git(main, "worktree", "add", "--quiet", "--detach", str(candidate), base)
        try:
            yield candidate
        finally:
            # 충돌 파일 및 테스트 산출물은 이 호출이 만든 임시 작업 폴더에만 있다.
            git(main, "worktree", "remove", "--force", str(candidate))


def integrate(action, main, peers):
    if len(set(peers)) != len(peers):
        raise ValueError("같은 슬롯을 두 번 지정했어요.")
    branches = {main: "main"}
    for peer in peers:
        branches[peer] = peer.name[len(main.name) + 1:]
    tips = {folder: snapshot(folder, branch) for folder, branch in branches.items()}
    with temporary_checkout(main, tips[main]) as candidate:
        for index, peer in enumerate(peers):
            # 매 단계가 직전까지 합친 결과를 기반으로 한다.
            result = subprocess.run(
                ["git", "-c", "rerere.enabled=false", "-c", "merge.autoStash=false",
                 "merge", "--ff", "--no-squash", "--commit", "--no-edit", tips[peer]],
                cwd=candidate, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            )
            if result.returncode:
                conflicts = git(candidate, "-c", "core.quotePath=false", "diff", "--name-only", "--diff-filter=U")
                if conflicts:
                    previous = " + ".join(f"{branches[p]}@{tips[p][:9]}" for p in [main, *peers[:index]])
                    raise ValueError(f"{previous}에 {branches[peer]}@{tips[peer][:9]} 병합 중 충돌\n{conflicts}\n"
                                     "해당 팀원 브랜치에서 충돌을 해결하고 커밋한 뒤 다시 검사하세요.")
                raise ValueError(f"{branches[peer]} 병합 검사에 실패했어요.\n{result.stdout.strip()}")
        combined = git(candidate, "rev-parse", "HEAD")
        if action == "merge" and combined != tips[main]:
            # Makefile이 공백을 포함한 절대 경로를 단어 단위로 나누지 않도록 PATH로 전달한다.
            python = main / ".venv/bin/python"
            if not python.is_file():
                python = Path(sys.executable)
            env = dict(os.environ, PATH=str(python.parent) + os.pathsep + os.environ["PATH"])
            subprocess.run(["make", "sense-verify", f"PY={python.name}"], cwd=candidate, env=env, check=True)
            if git(candidate, "rev-parse", "HEAD") != combined or git(candidate, "diff", "--name-only", "HEAD"):
                raise ValueError("검증 과정에서 검사 대상 코드가 바뀌었어요. 변경을 확인하고 다시 실행하세요.")

        # 검사 도중 팀원이 새 커밋을 추가했거나 작업을 시작했으면 다시 검사한다.
        for folder, branch in branches.items():
            if snapshot(folder, branch) != tips[folder]:
                raise ValueError(f"검사 도중 {branch}가 바뀌었어요. 최신 커밋으로 다시 실행하세요.")
        if combined == tips[main]:
            print("선택한 팀원의 커밋은 모두 main에 포함되어 있어요. 충돌이 없어요.")
        elif action == "check-merge":
            print("선택한 팀원을 지정한 순서로 합쳤을 때 Git 충돌이 없어요.")
        else:
            subprocess.run(["git", "merge", "--ff-only", "--no-autostash", "--no-overwrite-ignore",
                            "--no-squash", combined], cwd=main, check=True)
            print("검증된 팀원 커밋을 main에 반영했어요.")


def run():
    action, root, *paths = sys.argv[1:]
    main = Path(root)
    peers = [Path(path) for path in paths]
    if action == "merge":
        # 동시에 실행된 두 리드 명령이 같은 기준 커밋으로 결과를 반영하지 않게 한다.
        common = Path(git(main, "rev-parse", "--path-format=absolute", "--git-common-dir"))
        with (common / "sense27-merge.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            integrate(action, main, peers)
    else:
        integrate(action, main, peers)


if __name__ == "__main__":
    try:
        run()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))

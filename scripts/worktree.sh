#!/usr/bin/env bash
# Codex 작업 폴더(git worktree)를 만든다/맞춘다. Codex가 파일을 고치는 일은 여기서만 한다.
#   bash scripts/worktree.sh          # 없으면 ../lotte-ax-kit-codex (codex 브랜치) 생성, 가상환경·원본 자료 링크
#   bash scripts/worktree.sh sync     # 메인의 최신 커밋을 codex 브랜치로 합침(Codex 작업 시작 전에)
#   bash scripts/worktree.sh status   # 두 폴더의 커밋 차이
#   메인으로 가져오기(리드, 팀원이 멈춘 때): git merge codex  또는  git cherry-pick <커밋>
set -euo pipefail
cd "$(dirname "$0")/.."
export DEVELOPER_DIR=${DEVELOPER_DIR:-/Library/Developer/CommandLineTools}
MAIN="$PWD"; WT="$(cd .. && pwd)/lotte-ax-kit-codex"; BR=codex
CUR=$(git rev-parse --abbrev-ref HEAD)

case "${1:-create}" in
  create)
    if [ ! -d "$WT" ]; then
      if git show-ref --verify --quiet "refs/heads/$BR"; then git worktree add "$WT" "$BR"; else git worktree add -b "$BR" "$WT" HEAD; fi
    fi
    # 가상환경과 원본 자료는 링크(복사·수정하지 않음). outputs/는 따로 둬서 결과가 섞이지 않게
    [ -e "$WT/.venv" ] || ln -s "$MAIN/.venv" "$WT/.venv"
    if [ ! -L "$WT/data/raw" ]; then rm -rf "$WT/data/raw"; ln -s "$MAIN/data/raw" "$WT/data/raw"; fi
    mkdir -p "$WT/outputs"
    # 링크 때문에 git 상태가 더러워지지 않게(실수로 README 삭제를 커밋하지 않도록)
    git -C "$WT" update-index --skip-worktree data/raw/README.md
    EX="$(git rev-parse --git-common-dir)/info/exclude"; mkdir -p "$(dirname "$EX")"
    grep -qx '/.venv' "$EX" 2>/dev/null || echo '/.venv' >> "$EX"
    grep -qx '/data/raw' "$EX" 2>/dev/null || echo '/data/raw' >> "$EX"
    echo "Codex 작업 폴더: $WT (브랜치 $BR)"
    echo "열기: cd \"$WT\" && codex"
    ;;
  sync)
    git -C "$WT" merge --no-edit "$CUR" && echo "메인($CUR) → $BR 합침 완료" ;;
  status)
    echo "메인에만 있는 커밋:"; git log --oneline "$BR..$CUR" | head
    echo "codex에만 있는 커밋:"; git log --oneline "$CUR..$BR" | head
    git -C "$WT" status --short | head ;;
  *) echo "사용: bash scripts/worktree.sh [create|sync|status]"; exit 1 ;;
esac

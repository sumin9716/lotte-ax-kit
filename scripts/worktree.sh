#!/usr/bin/env bash
# Codex 작업 폴더(git worktree)를 만든다/맞춘다. Codex가 파일을 고치는 일은 여기서만 한다.
# 파일을 고치는 Codex는 동시에 최대 3개 — 서로 덮어쓰지 않게 하나당 폴더·브랜치를 따로 쓴다.
#   1번: ../lotte-ax-kit-codex (codex 브랜치) · 2번: ../lotte-ax-kit-codex2 (codex2) · 3번: ../lotte-ax-kit-codex3 (codex3)
#   bash scripts/worktree.sh            # 3개 다 없으면 만들고 가상환경·원본 자료 링크(개수: N=1 bash scripts/worktree.sh)
#   bash scripts/worktree.sh sync       # 메인의 최신 커밋을 모든 codex 브랜치로 합침(Codex 작업 시작 전에)
#   bash scripts/worktree.sh status     # 메인과 각 폴더의 커밋 차이
#   메인으로 가져오기(리드, 팀원이 멈춘 때): git merge codex codex2 codex3  또는  git cherry-pick <커밋>
set -euo pipefail
cd "$(dirname "$0")/.."
export DEVELOPER_DIR=${DEVELOPER_DIR:-/Library/Developer/CommandLineTools}
MAIN=$(cd "$(git rev-parse --git-common-dir)/.." && pwd)   # 작업 폴더에서 실행해도 메인 폴더를 가리킨다
PARENT=$(dirname "$MAIN"); N=${N:-3}
CUR=$(git -C "$MAIN" rev-parse --abbrev-ref HEAD)
slot() { if [ "$1" = 1 ]; then echo "$PARENT/lotte-ax-kit-codex codex"; else echo "$PARENT/lotte-ax-kit-codex$1 codex$1"; fi; }

case "${1:-create}" in
  create)
    EX="$(git rev-parse --git-common-dir)/info/exclude"; mkdir -p "$(dirname "$EX")"
    grep -qx '/.venv' "$EX" 2>/dev/null || echo '/.venv' >> "$EX"
    grep -qx '/data/raw' "$EX" 2>/dev/null || echo '/data/raw' >> "$EX"
    for i in $(seq 1 "$N"); do
      read -r WT BR <<<"$(slot "$i")"
      if [ ! -d "$WT" ]; then
        if git show-ref --verify --quiet "refs/heads/$BR"; then git -C "$MAIN" worktree add "$WT" "$BR"; else git -C "$MAIN" worktree add -b "$BR" "$WT" "$CUR"; fi
      fi
      # 가상환경과 원본 자료는 링크(복사·수정하지 않음). outputs/는 따로 둬서 결과가 섞이지 않게
      [ -e "$WT/.venv" ] || ln -s "$MAIN/.venv" "$WT/.venv"
      if [ ! -L "$WT/data/raw" ]; then rm -rf "$WT/data/raw"; ln -s "$MAIN/data/raw" "$WT/data/raw"; fi
      mkdir -p "$WT/outputs"
      # 링크 때문에 git 상태가 더러워지지 않게(실수로 README 삭제를 커밋하지 않도록)
      git -C "$WT" update-index --skip-worktree data/raw/README.md
      echo "Codex 작업 폴더 $i: $WT (브랜치 $BR) · 열기: cd \"$WT\" && codex"
    done ;;
  sync)
    for i in $(seq 1 "$N"); do read -r WT BR <<<"$(slot "$i")"; [ -d "$WT" ] || continue
      git -C "$WT" merge --no-edit "$CUR" && echo "메인($CUR) → $BR 합침 완료"; done ;;
  status)
    for i in $(seq 1 "$N"); do read -r WT BR <<<"$(slot "$i")"; [ -d "$WT" ] || continue
      echo "== $BR ($WT)"
      echo "메인에만 있는 커밋:"; git -C "$MAIN" log -10 --oneline "$BR..$CUR"
      echo "${BR}에만 있는 커밋:"; git -C "$MAIN" log -10 --oneline "$CUR..$BR"
      git -C "$WT" status --short | sed -n '1,10p'; done ;;
  *) echo "사용: bash scripts/worktree.sh [create|sync|status]"; exit 1 ;;
esac

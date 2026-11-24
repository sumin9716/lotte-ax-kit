#!/usr/bin/env bash
# 본선 Codex 팀원마다 별도 폴더와 브랜치를 사용한다. 첫 슬롯의 브랜치는 codex, 나머지는 codex2~codex6이다.
#   bash scripts/worktree.sh [create|sync|status]  (범위를 줄이려면 N=1~6)
#   bash scripts/worktree.sh path 4
#   bash scripts/worktree.sh check-merge [1 2 ...]  # 선택한 순서로 충돌 검사 (기본 전체)
#   bash scripts/worktree.sh merge 1 2 ...          # 결합된 코드 검증 후 메인에 반영
set -euo pipefail
cd "$(dirname "$0")/.."
export DEVELOPER_DIR=${DEVELOPER_DIR:-/Library/Developer/CommandLineTools}

# Git의 첫 항목은 주 작업 폴더이다. 어느 연결된 worktree에서 호출해도 같은 경로를 쓴다.
IFS= read -r -d '' primary < <(git worktree list --porcelain -z)
MAIN=${primary#worktree }
COMMON=$(git rev-parse --path-format=absolute --git-common-dir)
N=${N:-6}
action=${1:-create}

die() { echo "$*" >&2; exit 1; }

select_slot() {
  case "$1" in
    1) BR=codex ;;
    [2-6]) BR=codex$1 ;;
    *) die "슬롯은 1~6 중 하나여야 해요." ;;
  esac
  WT="$MAIN-$BR"
}

if [ "$action" = path ] && [ "$#" = 2 ]; then
  select_slot "$2"
  printf '%s\n' "$WT"
  exit 0
fi
verify_worktree() {
  [ ! -L "$WT" ] && [ -f "$WT/.git" ] &&
    [ "$(git -C "$WT" rev-parse --path-format=absolute --git-common-dir)" = "$COMMON" ] &&
    [ "$(git -C "$WT" symbolic-ref -q HEAD)" = "refs/heads/$BR" ] ||
    die "$WT 경로와 $BR 브랜치가 이 저장소의 팀원 worktree로 일치하는지 확인해 주세요."
}

if [ "$action" = check-merge ] || [ "$action" = merge ]; then
  shift
  if [ "$#" = 0 ]; then
    [ "$action" = check-merge ] || die "메인에 반영할 슬롯 번호를 지정해 주세요. 예: bash scripts/worktree.sh merge 1 2"
    set -- 1 2 3 4 5 6
  fi
  peers=()
  for i in "$@"; do
    select_slot "$i"
    verify_worktree
    peers+=("$WT")
  done
  exec python3 "$MAIN/scripts/merge_worktrees.py" "$action" "$MAIN" "${peers[@]}"
fi
case "$action" in create|sync|status) ;; *) die "사용: bash scripts/worktree.sh [create|sync|status|path|check-merge|merge]" ;; esac
[ "$#" -le 1 ] || die "예상하지 않은 인자가 있어요."
case "$N" in [1-6]) ;; *) die "N은 1~6 중 하나여야 해요." ;; esac
base=$(git -C "$MAIN" rev-parse HEAD)

share_data() {
  if [ ! -e "$WT/.venv" ] && [ ! -L "$WT/.venv" ]; then
    ln -s "$MAIN/.venv" "$WT/.venv"
  fi
  mkdir -p "$WT/outputs"
  # 예전 worktree는 raw 전체가 링크다. 새 worktree에서는 README 등 추적 파일과 개인 자료를 보존한다.
  if [ ! -L "$WT/data/raw" ] && [ -d "$MAIN/data/raw" ]; then
    mkdir -p "$WT/data/raw"
    local source_file relative destination
    shopt -s nullglob dotglob
    for source_file in "$MAIN"/data/raw/*; do
      relative="data/raw/${source_file##*/}"
      destination="$WT/$relative"
      [ ! -e "$destination" ] && [ ! -L "$destination" ] || continue
      # 다른 작업자가 옮겼거나 지운 추적 파일을 링크로 되살리지 않는다.
      if git -C "$WT" cat-file -e "HEAD:$relative" 2>/dev/null ||
          git -C "$WT" ls-files --error-unmatch -- "$relative" >/dev/null 2>&1; then
        continue
      fi
      ln -s "$source_file" "$destination"
    done
    shopt -u nullglob dotglob
  fi
}

if [ "$action" = create ]; then
  # Git의 디렉터리 제외 패턴은 .venv 링크에는 적용되지 않는다. 예전 raw 링크도 계속 제외한다.
  exclude="$COMMON/info/exclude"
  mkdir -p "$COMMON/info"
  for pattern in '/.venv' '/data/raw'; do
    grep -Fxq "$pattern" "$exclude" 2>/dev/null || printf '%s\n' "$pattern" >> "$exclude"
  done
fi

for ((i=1; i<=N; i++)); do
  select_slot "$i"
  if [ ! -e "$WT" ] && [ ! -L "$WT" ]; then
    [ "$action" = create ] || continue
    if git -C "$MAIN" show-ref --verify --quiet "refs/heads/$BR"; then
      git -C "$MAIN" worktree add "$WT" "$BR"
    else
      git -C "$MAIN" worktree add -b "$BR" "$WT" "$base"
    fi
  fi
  verify_worktree
  case "$action" in
    create)
      share_data
      printf 'Codex %s: %s (%s)\n' "$i" "$WT" "$BR"
      ;;
    sync)
      if git -C "$WT" merge-base --is-ancestor "$base" HEAD; then
        continue
      fi
      [ -z "$(git -C "$WT" status --porcelain)" ] || die "$BR 에 작업 중인 변경이 있어요. 변경을 정리한 뒤 동기화해 주세요."
      git -C "$WT" merge --ff-only --no-overwrite-ignore "$base" ||
        die "$BR 의 커밋을 확인하고 메인과 수동 통합해 주세요."
      ;;
    status)
      printf '== %s (%s)\n메인에만 있는 커밋:\n' "$BR" "$WT"
      git -C "$WT" log -10 --oneline "HEAD..$base"
      echo "${BR}에만 있는 커밋:"
      git -C "$WT" log -10 --oneline "$base..HEAD"
      git -C "$WT" status --short | sed -n '1,10p'
      ;;
  esac
done

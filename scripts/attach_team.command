#!/bin/bash
# 본선 팀 세션(ax-sense27)을 연다. 더블클릭하거나 team.sh가 자동으로 연다.
#  - iTerm2에서 열리면: tmux -CC(통합 모드) → 리드·팀원 칸이 iTerm2의 진짜 창 분할로 보인다(공식 문서 권장 방식).
#    창이 작게 열리면 초록 버튼(또는 Cmd+Enter 전체 화면)으로 키운다. 칸 배치는 창 크기에 맞춰 자동으로 다시 잡힌다.
#    칸 클릭으로 팀원 선택, Cmd+Option+방향키로 칸 이동.
#  - 기본 터미널에서 열리면: 일반 tmux 화면(창을 220×56으로 키움).
S="${1:-ax-sense27}"
export PATH="${PATH:-/usr/bin:/bin:/usr/sbin:/sbin}:/opt/homebrew/bin:/usr/local/bin"
tmux_bin=$(type -P tmux) || { echo 'tmux를 찾을 수 없어요.' >&2; exit 1; }
if [ "$TERM_PROGRAM" = "iTerm.app" ]; then
  exec "$tmux_bin" -CC attach -t "=$S"
fi
printf '\e[3;0;0t\e[8;56;220t'
exec "$tmux_bin" attach -t "=$S"

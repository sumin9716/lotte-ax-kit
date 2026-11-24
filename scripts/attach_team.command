#!/bin/bash
# 본선 팀 세션(ax-sense27)을 연다. 더블클릭하거나 team.sh가 자동으로 연다.
#  - 본선은 리드와 Codex 팀원 여섯 명이 각각 tmux 창을 쓴다.
#    일반 tmux에서는 Ctrl+b를 누른 뒤 w로 창을 고른다. iTerm2에서는 통합 모드로 연결한다.
#  - 기본 터미널에서 열리면: 일반 tmux 화면(창을 220×56으로 키움).
S="${1:-ax-sense27}"
export PATH="${PATH:-/usr/bin:/bin:/usr/sbin:/sbin}:/opt/homebrew/bin:/usr/local/bin"
tmux_bin=$(type -P tmux) || { echo 'tmux를 찾을 수 없어요.' >&2; exit 1; }
if [ "$TERM_PROGRAM" = "iTerm.app" ]; then
  exec "$tmux_bin" -CC attach -t "=$S"
fi
printf '\e[3;0;0t\e[8;56;220t'
exec "$tmux_bin" attach -t "=$S"

#!/bin/bash
# 팀 tmux 세션의 칸 배치·제목을 맞춘다(team.sh가 훅으로 부른다. 직접 실행해도 된다).
#  - 배치: 리드 왼쪽 큰 칸, 팀원 오른쪽 쌓기(main-vertical). Claude Code가 칸을 만든 뒤 크기를 바꾸므로 잠깐 기다렸다 맞춘다.
#  - 제목: 팀원 프로세스의 --agent-name을 읽어 한국어 역할 이름으로 붙인다(Claude Code의 제목 덮어쓰기는 꺼 둔다).
S="${1:-ax-team}"; DELAY="${2:-1.5}"
sleep "$DELAY"
tmux has-session -t "$S" 2>/dev/null || exit 0
tmux select-layout -t "$S" main-vertical 2>/dev/null
tmux list-panes -t "$S" -F '#{pane_id} #{pane_pid} #{pane_index}' | while read -r id pid idx; do
  args=$(ps -o args= -p "$pid" 2>/dev/null)
  name=$(printf '%s' "$args" | sed -nE 's/.*--agent-name ([^ ]+).*/\1/p')
  case "$name" in
    data-engineer) t="자료 담당" ;; model-engineer) t="예측 담당" ;; app-engineer) t="화면·Agent 담당" ;;
    "") [ "$idx" = 1 ] && t="리드" || t="" ;; *) t="$name" ;;
  esac
  [ -n "$t" ] && tmux select-pane -t "$id" -T "$t"
done

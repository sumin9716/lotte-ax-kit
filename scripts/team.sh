#!/usr/bin/env bash
# 에이전트 팀 시작: 리드 Claude Code를 팀 프롬프트와 함께 연다.
#   bash scripts/team.sh "작업 내용"          # 지금 터미널에서(팀원은 한 창 안에서 전환)
#   bash scripts/team.sh tmux "작업 내용"     # tmux 세션 ax-team 에서(팀원마다 칸이 나뉨, 맥이면 터미널 창이 자동으로 열림)
#   NO_ATTACH_WINDOW=1 bash scripts/team.sh tmux "..."   # 창 없이 백그라운드로만
#   USE_TERMINAL=1 bash scripts/team.sh tmux "..."       # iTerm2가 있어도 기본 터미널로
set -euo pipefail
cd "$(dirname "$0")/.."
export DEVELOPER_DIR=${DEVELOPER_DIR:-/Library/Developer/CommandLineTools}  # Xcode 라이선스 미동의 우회
MODE=plain
if [ "${1:-}" = "tmux" ]; then MODE=tmux; shift; fi
TASK=${1:-"(리드에게 작업을 직접 알려 주세요)"}

# 품질 검사 기준: 지금 data/raw 상태를 원본 기준으로 저장
rm -f .claude/gate_raw.json .claude/gate_state.json
echo '{}' | .venv/bin/python .claude/hooks/task_gate.py >/dev/null 2>&1 || true
# 모니터가 켜져 있지 않으면 켠다(있을 때만)
[ -x "$HOME/agent-monitor/start.sh" ] && bash "$HOME/agent-monitor/start.sh" >/dev/null 2>&1 || true

PROMPT="$(cat prompts/06_팀.md)
$TASK"
if [ "$MODE" = tmux ]; then
  command -v tmux >/dev/null || { echo "tmux가 없어요: brew install tmux"; exit 1; }
  if [ -n "${TMUX:-}" ]; then exec claude "$PROMPT"; fi
  open_win() {  # 맥이면 터미널 창을 열어 세션에 붙인다(.command 파일은 터미널 조작 권한 없이도 열린다)
    [ "$(uname)" = Darwin ] && [ -z "${NO_ATTACH_WINDOW:-}" ] || return 0
    if [ -d /Applications/iTerm.app ] && [ -z "${USE_TERMINAL:-}" ]; then
      open -a iTerm scripts/attach_team.command 2>/dev/null || true   # iTerm2 통합 모드(tmux -CC)
    else
      open scripts/attach_team.command 2>/dev/null || true             # 기본 터미널 + tmux
    fi
  }
  tmux has-session -t ax-team 2>/dev/null && { echo "ax-team 세션이 이미 있어요. 창을 열게요(직접: tmux attach -t ax-team)"; open_win; exit 0; }
  printf '%s' "$PROMPT" > .claude/.team_prompt
  tmux new-session -d -s ax-team -c "$PWD" "claude \"\$(cat .claude/.team_prompt)\"; rm -f .claude/.team_prompt"
  # 팀 화면 배치: 리드는 왼쪽 큰 칸(55%), 팀원은 오른쪽에 위아래로 쌓는다(main-vertical).
  # 팀원 칸이 생기거나 닫힐 때마다 다시 맞춘다. 칸은 마우스로 클릭해서 고르고, 그 칸에서 바로 팀원에게 말한다.
  tmux set-option -t ax-team main-pane-width 55% \; \
       set-option -t ax-team mouse on \; \
       set-option -t ax-team pane-border-status top \; \
       set-option -t ax-team pane-border-format " #{?pane_active,▶ ,}#{pane_index} #{?#{==:#{pane_title},#{host}},#{pane_current_command},#{pane_title}} " \; \
       set-option -t ax-team allow-set-title off \; \
       set-hook -t ax-team after-split-window "run-shell -b '$PWD/scripts/team_layout.sh ax-team 1.5'" \; \
       set-hook -t ax-team pane-exited "run-shell -b '$PWD/scripts/team_layout.sh ax-team 0.5'" \; \
       set-hook -t ax-team client-resized "run-shell -b '$PWD/scripts/team_layout.sh ax-team 0.3'"
  # Claude Code는 칸을 만든 뒤 크기를 바꾸고 제목을 세션 이름으로 덮어쓴다 → 잠깐 뒤 배치를 다시 맞추고 역할 이름을 붙인다(team_layout.sh)
  tmux select-pane -t ax-team -T "리드"
  open_win
  echo "팀 세션을 열고 터미널 창을 띄웠어요. 창을 닫았으면: tmux attach -t ax-team 또는 scripts/attach_team.command 더블클릭 (모니터: http://127.0.0.1:4820)"
else
  exec claude "$PROMPT"
fi

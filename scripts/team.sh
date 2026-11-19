#!/usr/bin/env bash
# 에이전트 팀 시작: 리드 Claude Code를 팀 프롬프트와 함께 연다.
#   bash scripts/team.sh "작업 내용"          # 지금 터미널에서(팀원은 한 창 안에서 전환)
#   bash scripts/team.sh tmux "작업 내용"     # tmux 세션 ax-team 에서(팀원마다 칸이 나뉨)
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
  tmux has-session -t ax-team 2>/dev/null && { echo "ax-team 세션이 이미 있어요: tmux attach -t ax-team"; exit 0; }
  printf '%s' "$PROMPT" > .claude/.team_prompt
  tmux new-session -d -s ax-team -c "$PWD" "claude \"\$(cat .claude/.team_prompt)\"; rm -f .claude/.team_prompt"
  echo "팀 세션을 열었어요. 들어가기: tmux attach -t ax-team   (모니터: http://127.0.0.1:4820)"
else
  exec claude "$PROMPT"
fi

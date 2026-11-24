#!/usr/bin/env bash
# 본선 팀: bash scripts/team.sh [tmux] ["작업"]. 모의팀: --legacy.
set -euo pipefail
cd "$(dirname "$0")/.."
export DEVELOPER_DIR=${DEVELOPER_DIR:-/Library/Developer/CommandLineTools}
# 예약 실행과 Finder에서는 로그인 셸의 Homebrew 및 Claude 사용자 경로가 빠질 수 있다.
export PATH="${PATH:-/usr/bin:/bin:/usr/sbin:/sbin}:/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin"
# Claude가 직접 시작하는 companion에도 프로젝트용 Codex를 전달한다.
project_codex_bin="$HOME/.local/share/lotte-ax-kit/codex/0.172.0/bin"
if [ -x "$project_codex_bin/codex" ]; then export PATH="$project_codex_bin:$PATH"; fi
mode=plain
profile=sense27
dry_run=0
while [ "$#" -gt 0 ]; do
  case "$1" in
    tmux) mode=tmux ;;
    --legacy) profile=legacy ;;
    --dry-run) dry_run=1 ;;
    --help|-h) echo 'bash scripts/team.sh [tmux] [--legacy] [--dry-run] ["작업 내용"]'; exit 0 ;;
    --) shift; break ;;
    *) break ;;
  esac
  shift
done
if [ "$#" -gt 1 ]; then
  echo '작업 내용은 따옴표 한 쌍으로 묶어 주세요.' >&2
  exit 2
fi
if [ "$profile" = sense27 ]; then
  session=ax-sense27
  prompt_file=prompts/06_팀.md
  attach=scripts/attach_team.command
  data_dir="$PWD/data/sense27/data"
  task=${1:-"data/sense27/docs/eval_report.md의 인계 항목부터 진행하세요."}
else
  session=ax-team
  prompt_file=prompts/06_팀_모의.md
  attach=scripts/attach_legacy_team.command
  data_dir="$PWD/data/raw"
  task=${1:-"(리드에게 작업을 직접 알려 주세요)"}
fi
export AX_TEAM_PROFILE="$profile" AX_TEAM_DATA_DIR="$data_dir"
claude_bin=$(type -P claude || true)
tmux_bin=$(type -P tmux || true)
prompt="$(cat "$prompt_file")
작업 폴더: $PWD
자료 폴더: $AX_TEAM_DATA_DIR
$task"
if [ "$dry_run" = 1 ]; then
  printf 'profile=%s\nmode=%s\nsession=%s\nprompt=%s\ndata=%s\n' "$profile" "$mode" "$session" "$prompt_file" "$data_dir"
  printf 'claude=%s\ntmux=%s\n' "${claude_bin:-미설치}" "${tmux_bin:-미설치}"
  printf 'codex=%s\n' "$(type -P codex || printf '미설치')"
  printf '%s\n' "$prompt"
  exit 0
fi

attach_session() {
  if [ -n "${TMUX:-}" ]; then
    "$tmux_bin" switch-client -t "=$session"
  elif [ -z "${NO_ATTACH_WINDOW:-}" ] && [ "$(uname)" = Darwin ]; then
    if [ -d /Applications/iTerm.app ] && [ -z "${USE_TERMINAL:-}" ]; then
      open -a iTerm "$attach" || true
    else
      open "$attach" || true
    fi
  elif [ -z "${NO_ATTACH_WINDOW:-}" ] && [ -t 0 ]; then
    "$tmux_bin" attach -t "=$session"
  fi
}

if [ "$mode" = tmux ]; then
  [ -n "$tmux_bin" ] || { echo 'tmux를 찾을 수 없어요.' >&2; exit 1; }
  if "$tmux_bin" has-session -t "=$session" 2>/dev/null; then
    previous_root=$("$tmux_bin" display-message -p -t "=$session" '#{session_path}')
    if [ -n "$previous_root" ] && [ "$previous_root" != "$PWD" ]; then
      echo "$session 세션은 $previous_root 에서 실행 중이에요. 그 폴더에서 재접속하거나 이 폴더에서 tmux 옵션 없이 시작해 주세요." >&2
      exit 1
    fi
    echo "$session 세션에 다시 연결해요. 직접 연결하려면 tmux attach -t $session 을 실행하세요."
    attach_session
    exit 0
  fi
fi

# 시작 시 원본 기준만 확인한다. 기존 팀에 다시 붙을 때 기준이나 횟수를 지우지 않는다.
[ -n "$claude_bin" ] || { echo 'Claude Code 실행 파일을 찾을 수 없어요.' >&2; exit 1; }
bash scripts/py .claude/hooks/task_gate.py --init-raw
[ -x "$HOME/agent-monitor/start.sh" ] && bash "$HOME/agent-monitor/start.sh" >/dev/null 2>&1 || true
if [ "$mode" = plain ]; then
  exec "$claude_bin" "$prompt"
fi

# 서버가 예전 환경으로 먼저 떠 있었어도 새 팀과 팀원의 창에 같은 자료·검사 모드를 전달한다.
"$tmux_bin" new-session -d -s "$session" -c "$PWD" \
     -e "AX_TEAM_PROFILE=$profile" -e "AX_TEAM_DATA_DIR=$data_dir" \
     -e "PATH=$PATH" -e "DEVELOPER_DIR=$DEVELOPER_DIR" "$claude_bin" "$prompt"
"$tmux_bin" set-option -t "=$session" main-pane-width 55% \; \
     set-option -t "=$session" mouse on \; \
     set-option -t "=$session" pane-border-status top \; \
     set-option -t "=$session" pane-border-format " #{?pane_active,▶ ,}#{pane_index} #{?#{==:#{pane_title},#{host}},#{pane_current_command},#{pane_title}} " \; \
     set-option -t "=$session" allow-set-title off \; \
     set-hook -t "=$session" after-split-window "run-shell -b '\"$PWD/scripts/team_layout.sh\" $session 1.5'" \; \
     set-hook -t "=$session" pane-exited "run-shell -b '\"$PWD/scripts/team_layout.sh\" $session 0.5'" \; \
     set-hook -t "=$session" client-resized "run-shell -b '\"$PWD/scripts/team_layout.sh\" $session 0.3'"
"$tmux_bin" select-pane -t "=$session" -T "리드"
echo "$session 세션을 열었어요. 다시 연결하려면 tmux attach -t $session 또는 $attach 을 사용하세요."
attach_session

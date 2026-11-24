#!/usr/bin/env bash
# 본선 팀: bash scripts/team.sh [tmux] ["작업"]. 모의팀: --legacy.
set -euo pipefail
cd "$(dirname "$0")/.."
export DEVELOPER_DIR=${DEVELOPER_DIR:-/Library/Developer/CommandLineTools}
# 예약 실행과 Finder에서는 로그인 셸의 Homebrew 및 Claude 사용자 경로가 빠질 수 있다.
export PATH="${PATH:-/usr/bin:/bin:/usr/sbin:/sbin}:/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin"
# 본선의 여섯 작업 창과 모의팀 companion에 프로젝트용 Codex를 전달한다.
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
attach_mode=$mode
if [ "$profile" = sense27 ]; then
  cd -P "$(git rev-parse --git-common-dir)/.."
  mode=tmux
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
codex_bin=$(type -P codex || true)
prompt="$(cat "$prompt_file")
작업 폴더: $PWD
자료 폴더: $AX_TEAM_DATA_DIR
$task"
if [ "$dry_run" = 1 ]; then
  printf 'profile=%s\nmode=%s\nsession=%s\nprompt=%s\ndata=%s\n' "$profile" "$mode" "$session" "$prompt_file" "$data_dir"
  printf 'claude=%s\ntmux=%s\n' "${claude_bin:-미설치}" "${tmux_bin:-미설치}"
  printf 'codex=%s\n' "${codex_bin:-미설치}"
  if [ "$profile" = sense27 ]; then
    printf 'claude_leads=1\ncodex_peers=6\nsubagents=0\n'
    for slot in 1 2 3 4 5 6; do
      printf 'codex-%s=%s\n' "$slot" "$(bash scripts/worktree.sh path "$slot")"
    done
  fi
  printf '%s\n' "$prompt"
  exit 0
fi

attach_session() {
  if [ -n "${NO_ATTACH_WINDOW:-}" ]; then return 0; fi
  if [ -n "${TMUX:-}" ]; then
    "$tmux_bin" switch-client -t "=$session"
  elif [ "$attach_mode" = plain ] && [ -t 0 ]; then
    "$tmux_bin" attach -t "=$session"
  elif [ "$(uname)" = Darwin ]; then
    if [ -d /Applications/iTerm.app ] && [ -z "${USE_TERMINAL:-}" ]; then
      open -a iTerm "$attach" || true
    else
      open "$attach" || true
    fi
  elif [ -t 0 ]; then
    "$tmux_bin" attach -t "=$session"
  fi
}

check_peer_windows() {
  local live_windows expected
  live_windows=$("$tmux_bin" list-panes -s -t "$1:" -F '#{window_name} #{pane_dead}')
  for expected in lead codex-1 codex-2 codex-3 codex-4 codex-5 codex-6; do
    if ! grep -qx "$expected 0" <<<"$live_windows"; then
      echo "$session 세션의 $expected 창이 닫혔거나 실행을 종료했어요. tmux attach -t $session 으로 상태를 확인하세요." >&2
      return 1
    fi
  done
  if [ "$(wc -l <<<"$live_windows")" -ne 7 ]; then
    echo "$session 세션에 별도 창이나 분할이 더 있어요. tmux attach -t $session 으로 구성을 확인하세요." >&2
    return 1
  fi
}

if [ "$mode" = tmux ]; then
  [ -n "$tmux_bin" ] || { echo 'tmux를 찾을 수 없어요.' >&2; exit 1; }
  if "$tmux_bin" has-session -t "=$session" 2>/dev/null; then
    previous_root=$("$tmux_bin" display-message -p -t "=$session:" '#{session_path}')
    if [ -n "$previous_root" ] && [ "$previous_root" != "$PWD" ]; then
      echo "$session 세션은 $previous_root 에서 실행 중이에요. 그 폴더에서 재접속해 주세요." >&2
      exit 1
    fi
    if [ "$profile" = sense27 ]; then
      if [ "$("$tmux_bin" show-options -qv -t "=$session:" @ax_team_format)" != claude1-codex6 ]; then
        echo "$session 세션이 시작 중이거나 이전 팀 구성이에요. tmux attach -t $session 으로 확인하세요. 이전 작업은 tmux rename-session -t =$session ax-sense27-previous 로 보관할 수 있어요." >&2
        exit 1
      fi
      check_peer_windows "=$session"
    fi
    echo "$session 세션에 다시 연결해요. 직접 연결하려면 tmux attach -t $session 을 실행하세요."
    attach_session
    exit 0
  fi
fi

# 시작 시 원본 기준만 확인한다. 기존 팀에 다시 붙을 때 기준이나 횟수를 지우지 않는다.
[ -n "$claude_bin" ] || { echo 'Claude Code 실행 파일을 찾을 수 없어요.' >&2; exit 1; }
if [ "$profile" = sense27 ]; then
  [ -n "$codex_bin" ] || { echo 'Codex CLI 실행 파일을 찾을 수 없어요.' >&2; exit 1; }
  python_bin=$(type -P python3) || { echo 'python3를 찾을 수 없어요.' >&2; exit 1; }
  mkdir -p outputs/sense27/team
  AX_TEAM_RUN_DIR=$(mktemp -d "$PWD/outputs/sense27/team/run.XXXXXXXX")
  export AX_TEAM_ROOT="$PWD" AX_TEAM_CODEX_BIN="$codex_bin" AX_TEAM_RUN_DIR
  team_id=''
  # 시작 도중 실패하면 이 호출이 만든 세션만 중단한다. 초기화된 작업 기록은 보존한다.
  cleanup_startup() {
    if [ -n "$team_id" ] && [ "$("$tmux_bin" show-environment -t "$team_id" AX_TEAM_RUN_DIR 2>/dev/null)" = "AX_TEAM_RUN_DIR=$AX_TEAM_RUN_DIR" ]; then
      "$tmux_bin" kill-session -t "$team_id" || true
    fi
    rmdir "$AX_TEAM_RUN_DIR" 2>/dev/null || true
  }
  trap cleanup_startup EXIT
  trap 'exit 1' HUP INT TERM
  # 이름을 먼저 선점해 중복 호출이 작업 폴더와 큐를 동시에 초기화하지 않게 한다.
  created=$("$tmux_bin" new-session -d -P -F '#{session_id} #{pane_id}' -s "$session" -n lead -c "$PWD" \
    -e "AX_TEAM_ROOT=$PWD" -e "AX_TEAM_RUN_DIR=$AX_TEAM_RUN_DIR" -e "AX_TEAM_CODEX_BIN=$codex_bin" \
    -e "AX_TEAM_PROFILE=$profile" -e "AX_TEAM_DATA_DIR=$data_dir" -e "PATH=$PATH" \
    -e "DEVELOPER_DIR=$DEVELOPER_DIR" -e "HOME=$HOME" sleep 86400)
  read -r team_id lead_pane <<<"$created"
fi
bash scripts/py .claude/hooks/task_gate.py --init-raw
[ -x "$HOME/agent-monitor/start.sh" ] && bash "$HOME/agent-monitor/start.sh" >/dev/null 2>&1 || true
if [ "$mode" = plain ]; then
  exec "$claude_bin" --settings '{"env":{"CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS":"1"}}' -- "$prompt"
fi

if [ "$profile" = sense27 ]; then
  N=6 bash scripts/worktree.sh create
  N=6 bash scripts/worktree.sh sync
  "$python_bin" scripts/team_mail.py init --task="$task"
  "$tmux_bin" set-option -t "$team_id:" mouse on
  fix_window_name() {
    "$tmux_bin" set-option -w -t "$1" automatic-rename off \; set-option -w -t "$1" allow-rename off
  }
  fix_window_name "$lead_pane"
  for slot in 1 2 3 4 5 6; do
    peer_dir=$(bash scripts/worktree.sh path "$slot")
    peer_pane=$("$tmux_bin" new-window -d -P -F '#{pane_id}' -t "$team_id:" -n "codex-$slot" -c "$peer_dir" \
      "$python_bin" "$PWD/scripts/team_mail.py" worker "$slot")
    fix_window_name "$peer_pane"
  done
  check_peer_windows "$team_id"
  # 여섯 작업 창이 준비된 뒤 임시 sleep을 Claude 리드로 교체한다.
  "$tmux_bin" respawn-pane -k -t "$lead_pane" -c "$PWD" "$claude_bin" \
    --settings '{"env":{"CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS":"0"}}' \
    --disallowedTools 'Agent,Task,TeamCreate' -- "$prompt"
  check_peer_windows "$team_id"
  "$tmux_bin" set-option -t "$team_id:" @ax_team_format claude1-codex6
  trap - EXIT HUP INT TERM
  echo "Claude 리드 1명과 Codex 팀원 6명의 창을 열었어요. tmux attach -t $session 으로 다시 연결할 수 있어요."
  attach_session
  exit 0
fi

# 서버가 예전 환경으로 먼저 떠 있었어도 새 팀과 팀원의 창에 같은 자료·검사 모드를 전달한다.
"$tmux_bin" new-session -d -s "$session" -c "$PWD" \
     -e "AX_TEAM_PROFILE=$profile" -e "AX_TEAM_DATA_DIR=$data_dir" \
     -e "PATH=$PATH" -e "DEVELOPER_DIR=$DEVELOPER_DIR" "$claude_bin" \
     --settings '{"env":{"CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS":"1"}}' -- "$prompt"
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

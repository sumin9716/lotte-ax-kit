#!/usr/bin/env bash
# Codex 전용 터미널: 시스템 한도가 낮으면 먼저 올리고(관리자 암호), 올린 한도로 Codex 작업 폴더에서 Codex를 띄운다.
#   bash scripts/codex_term.sh          # 지금 창에서 실행
#   bash scripts/codex_term.sh --window # 새 터미널 창을 열어 실행
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
CODEX_DIR=$(cd "$ROOT/../lotte-ax-kit-codex" && pwd)

if [ "${1:-}" = --window ]; then
  osascript -e "tell application \"Terminal\" to activate" \
            -e "tell application \"Terminal\" to do script \"printf '\\\\e]1;Codex\\\\a'; bash '$ROOT/scripts/codex_term.sh'\"" >/dev/null
  exit 0
fi

if [ "$(sysctl -n kern.maxprocperuid)" -lt 4000 ]; then
  echo "시스템 한도를 먼저 올려요. 맥 로그인 암호를 넣어 주세요."
  sudo bash "$ROOT/scripts/raise_limits.sh"
fi

# 이 창은 한도를 올리기 전에 열려 예전 한도를 물려받았으므로, 관리자 권한으로 한도를 올린 뒤 내 계정으로 돌아와 Codex를 띄운다.
exec sudo sh -c "ulimit -u 4000; ulimit -n 262144; exec sudo -u '$USER' env PATH='$PATH' HOME='$HOME' bash -c 'cd \"$CODEX_DIR\" && echo \"Codex 한도: 프로세스 \$(ulimit -u)개 · 파일 \$(ulimit -n)개\" && exec codex'"

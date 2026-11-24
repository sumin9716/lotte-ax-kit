#!/usr/bin/env bash
# Codex 전용 터미널: Codex 작업 폴더에서 Codex를 띄운다(Codex 한 개당 하위 에이전트 최대 8개라 macOS 기본 한도로 충분).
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

cd "$CODEX_DIR" && exec codex

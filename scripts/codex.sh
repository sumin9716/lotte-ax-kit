#!/usr/bin/env bash
# Codex 플러그인 명령을 셸에서 부른다(리드 Claude가 Bash로 실행할 수 있게). /codex:* 와 같은 동작.
#   bash scripts/codex.sh review --background --base HEAD~1   # 방금 커밋 리뷰(커밋 뒤엔 --base 필수)
#   bash scripts/codex.sh adversarial-review --background "미래 정보 누출 관점으로 봐줘"
#   bash scripts/codex.sh task "조사만: 실패하는 테스트 원인"      # 기본은 읽기 전용, 고치려면 --write (Codex 작업 폴더에서만)
#   bash scripts/codex.sh status | result | cancel
set -euo pipefail
cd "$(dirname "$0")/.."
export DEVELOPER_DIR=${DEVELOPER_DIR:-/Library/Developer/CommandLineTools}
C=$(ls -d "$HOME"/.claude/plugins/cache/openai-codex/codex/*/scripts/codex-companion.mjs 2>/dev/null | sort -V | tail -1)
[ -n "$C" ] || { echo "Codex 플러그인이 없어요: bash scripts/connect_codex.sh --install"; exit 1; }
if [ "${1:-}" = task ] && printf '%s ' "$@" | grep -q -- '--write' && [ "$(basename "$PWD")" = lotte-ax-kit ] && [ -z "${ALLOW_MAIN_WRITE:-}" ]; then
  echo "메인 폴더에서 Codex가 파일을 고치는 건 막아 뒀어요. Codex 작업 폴더에서 실행하세요: cd ../lotte-ax-kit-codex && bash scripts/codex.sh task --write ..."; exit 1
fi
# 모델·추론 수준은 ~/.codex/config.toml(gpt-6.2-astra · xhigh)로 고정. 다른 값을 넘기면 막는다.
for a in "$@"; do
  case "$a" in
    --model|--model=*|-m|--effort|--effort=*) echo "Codex 모델·추론 수준은 gpt-6.2-astra · xhigh로 고정이에요(~/.codex/config.toml). --model·--effort는 빼고 실행하세요."; exit 1 ;;
  esac
done
exec node "$C" "$@"

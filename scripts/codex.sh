#!/usr/bin/env bash
# Codex 플러그인 명령을 셸에서 부른다(리드 Claude가 Bash로 실행할 수 있게). /codex:* 와 같은 동작.
#   bash scripts/codex.sh review --background --base HEAD~1   # 방금 커밋 리뷰(커밋 뒤엔 --base 필수)
#   bash scripts/codex.sh adversarial-review --background "미래 정보 누출 관점으로 봐줘"
#   bash scripts/codex.sh task "조사만: 실패하는 테스트 원인"      # 기본은 읽기 전용, 고치려면 --write (Codex 작업 폴더에서만, 폴더당 1개)
#   동시에 최대 6개(고치기 3 + 리뷰·조사 3). 남은 메모리가 1GB보다 적으면 새 작업을 막는다.
#   bash scripts/codex.sh --slot 2 task --write --background "..."   # Codex 작업 폴더 2에서 고치기(1·2·3)
#   bash scripts/codex.sh status | result | cancel   (작업 폴더 것은 --slot N status)
set -euo pipefail
export DEVELOPER_DIR=${DEVELOPER_DIR:-/Library/Developer/CommandLineTools}
# Finder·예약 실행에서도 Homebrew의 Node와 Codex를 찾는다.
export PATH="${PATH:-/usr/bin:/bin:/usr/sbin:/sbin}:/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin"
# companion은 PATH에서 codex를 찾는다. 이 프로젝트용 설치가 있으면 우선한다.
project_codex_bin="$HOME/.local/share/lotte-ax-kit/codex/0.172.0/bin"
if [ -x "$project_codex_bin/codex" ]; then export PATH="$project_codex_bin:$PATH"; fi
cd "$(dirname "$0")/.."
# --slot N: Codex 작업 폴더 N(1=lotte-ax-kit-codex, 2=-codex2, 3=-codex3)에서 실행(리드가 cd 없이 부를 수 있게)
if [ "${1:-}" = --slot ]; then
  case "${2:-}" in 1) SFX="" ;; 2|3) SFX="$2" ;; *) echo "--slot 은 1·2·3 중 하나예요"; exit 1 ;; esac
  W="$(cd "$(git rev-parse --git-common-dir)/.." && pwd)"; W="$(dirname "$W")/lotte-ax-kit-codex$SFX"
  [ -d "$W" ] || { echo "Codex 작업 폴더가 없어요: bash scripts/worktree.sh"; exit 1; }
  cd "$W"; shift 2
fi
C=$(printf '%s\n' "$HOME"/.claude/plugins/cache/openai-codex/codex/*/scripts/codex-companion.mjs | sort -V | tail -1)
[ -f "$C" ] || { echo "Codex 플러그인이 없어요: bash scripts/connect_codex.sh --install"; exit 1; }
if [ "${1:-}" = task ] && printf '%s ' "$@" | grep -q -- '--write' && [ "$(basename "$PWD")" = lotte-ax-kit ] && [ -z "${ALLOW_MAIN_WRITE:-}" ]; then
  echo "메인 폴더에서 Codex가 파일을 고치는 건 막아 뒀어요. Codex 작업 폴더에서 실행하세요: cd ../lotte-ax-kit-codex && bash scripts/codex.sh task --write ..."; exit 1
fi
# 메모리 확인(8GB 맥): 새 Codex 작업을 시작하기 전에 남은 메모리가 1GB(CODEX_MIN_FREE_MB)보다 적으면 막는다.
case "${1:-}" in
  task|review|adversarial-review)
    FREE_MB=$(vm_stat | awk '/page size of/{ps=$8} /Pages free/{f=$3} /Pages inactive/{i=$3} /Pages speculative/{sp=$3} END{printf "%d",(f+i+sp)*ps/1048576}')
    if [ "$FREE_MB" -lt "${CODEX_MIN_FREE_MB:-1024}" ]; then
      echo "남은 메모리가 ${FREE_MB}MB라 새 Codex 작업을 시작하지 않아요(기준 ${CODEX_MIN_FREE_MB:-1024}MB). 돌던 작업이 끝난 뒤 다시 실행하세요: bash scripts/codex.sh status"; exit 1
    fi ;;
esac
# 파일을 고치는 Codex는 작업 폴더 하나에 1개만(같은 폴더에서 둘이 고치면 서로 덮어씀). 다른 폴더는 bash scripts/worktree.sh 로 만든 codex2·codex3.
if [ "${1:-}" = task ] && printf '%s ' "$@" | grep -q -- '--write' && node "$C" status 2>/dev/null | grep -q '| running |'; then
  echo "이 폴더($(basename "$PWD"))에서 Codex가 이미 돌고 있어요. 고치는 일은 비어 있는 다른 Codex 작업 폴더에서 실행하세요: $(for d in lotte-ax-kit-codex lotte-ax-kit-codex2 lotte-ax-kit-codex3; do [ "$d" = "$(basename "$PWD")" ] || printf "../%s " "$d"; done)"; exit 1
fi
# 모델·추론 수준은 ~/.codex/config.toml(gpt-6.2-astra · xhigh)로 고정. 다른 값을 넘기면 막는다.
for a in "$@"; do
  case "$a" in
    --model|--model=*|-m|--effort|--effort=*) echo "Codex 모델·추론 수준은 gpt-6.2-astra · xhigh로 고정이에요(~/.codex/config.toml). --model·--effort는 빼고 실행하세요."; exit 1 ;;
  esac
done
exec node "$C" "$@"

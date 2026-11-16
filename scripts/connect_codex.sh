#!/usr/bin/env bash
# Claude Code ↔ Codex 연결 준비(맥북에서 한 번):
#   Node 확인 → Codex CLI 확인(--install이면 설치) → 로그인 확인 → git 준비 → Claude Code에 OpenAI Codex 플러그인 설치
# 사용: bash scripts/connect_codex.sh [--install]
set -uo pipefail
cd "$(dirname "$0")/.."
say() { printf '%s\n' "$*"; }
need=0

# 1) Node 18.18 이상(플러그인 요구 사항)
if command -v node >/dev/null 2>&1; then
  if node -e 'const [a,b]=process.versions.node.split(".").map(Number);process.exit(a>18||(a===18&&b>=18)?0:1)'; then
    say "[OK] Node $(node -p 'process.versions.node')"
  else
    say "[!!] Node $(node -p 'process.versions.node') → 18.18 이상 필요: brew install node"; need=1
  fi
else
  say "[!!] Node 없음 → brew install node"; need=1
fi

# 2) Codex CLI
if ! command -v codex >/dev/null 2>&1 && [ "${1:-}" = "--install" ] && command -v npm >/dev/null 2>&1; then
  npm install -g @openai/codex || say "[!!] 설치 실패(권한 문제면 Node를 brew로 설치했는지 확인)"
fi
if command -v codex >/dev/null 2>&1; then
  say "[OK] $(codex --version 2>/dev/null | tail -1)"
  st=$(codex login status 2>&1)
  case "$st" in
    *"Not logged in"*) say "[--] Codex 로그인 필요 → codex login  (브라우저가 막히면 codex login --device-auth, 키로: printenv OPENAI_API_KEY | codex login --with-api-key)" ;;
    *"Logged in"*) say "[OK] Codex 로그인됨" ;;
    *) say "[--] 로그인 상태를 알 수 없음 → codex login status 로 직접 확인" ;;
  esac
else
  say "[!!] Codex CLI 없음 → npm install -g @openai/codex  (또는 bash scripts/connect_codex.sh --install)"; need=1
fi

# 3) git: Codex 리뷰는 git 변경분을 본다
if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  git init -q && say "[OK] git 저장소를 만들었어요"
fi
if ! git rev-parse HEAD >/dev/null 2>&1; then
  if [ -n "$(git config user.name)" ] && [ -n "$(git config user.email)" ]; then
    git add -A && git commit -qm "스타터 키트 초기 상태" && say "[OK] 첫 커밋(리뷰 기준점)을 만들었어요"
  else
    say "[--] git 사용자 이름·메일이 없어 첫 커밋을 못 했어요 → git config --global user.name \"이름\"; git config --global user.email \"메일\" 후 다시 실행"
  fi
else
  say "[OK] git 커밋 있음 ($(git log -1 --format=%h))"
fi

# 4) Claude Code 플러그인(사용자 범위: 모든 프로젝트에서 /codex:* 사용)
if command -v claude >/dev/null 2>&1; then
  if claude plugin list 2>/dev/null | grep -q "codex@openai-codex"; then
    say "[OK] Claude Code에 Codex 플러그인이 이미 있어요"
  else
    claude plugin marketplace add openai/codex-plugin-cc >/dev/null 2>&1 || true
    if claude plugin install codex@openai-codex >/dev/null 2>&1; then
      say "[OK] Claude Code에 Codex 플러그인을 설치했어요(codex@openai-codex)"
    else
      say "[!!] 플러그인 설치 실패 → Claude Code 안에서: /plugin marketplace add openai/codex-plugin-cc → /plugin install codex@openai-codex"; need=1
    fi
  fi
else
  say "[!!] claude 명령 없음 → Claude Code 설치 후 다시 실행"; need=1
fi

say ""
say "다음: 이 폴더에서 claude 실행 → /reload-plugins → /codex:setup  (자세한 사용법: docs/07_클로드_코덱스_연결.md)"
exit $need

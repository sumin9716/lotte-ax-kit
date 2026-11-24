#!/usr/bin/env bash
# 본선 환경 설치. 이전 모의 과제팩은 --legacy로 준비한다.
set -euo pipefail
cd "$(dirname "$0")/.."
case "${1:-}" in
  ""|--legacy) ;;
  *) echo "사용법: bash scripts/setup_env.sh [--legacy]" >&2; exit 2 ;;
esac
version_check='import sys; sys.exit(0 if sys.version_info >= (3, 11) else "Python 3.11 이상이 필요해요. 현재 " + sys.version.split()[0])'
if [ -x .venv/bin/python ]; then
  .venv/bin/python -c "$version_check"
else
  py=${PYTHON:-}
  if [ -n "$py" ]; then
    "$py" -c "$version_check"
  elif python3 -c "$version_check" 2>/dev/null; then
    py=python3
  else
    # macOS 기본 Python이 오래된 경우와 버전 이름으로만 설치된 Linux 환경을 함께 처리한다.
    IFS=: read -r -a dirs <<< "${PATH:-/usr/bin:/bin}"
    dirs+=(/opt/homebrew/bin /usr/local/bin /opt/homebrew/opt/python@*/bin /usr/local/opt/python@*/bin)
    for dir in "${dirs[@]}"; do
      for candidate in "${dir:-.}/python3" "${dir:-.}"/python3.[0-9][0-9]; do
        if [ -x "$candidate" ] && "$candidate" -c "$version_check" 2>/dev/null; then
          py=$candidate
          break 2
        fi
      done
    done
    if [ -z "$py" ]; then
      echo "Python 3.11 이상을 찾지 못했어요. PYTHON에 설치된 실행 파일 경로를 지정해 주세요." >&2
      exit 1
    fi
  fi
  "$py" -m venv .venv
fi
.venv/bin/python -m pip --disable-pip-version-check install -r requirements.txt -q
if [ "${1:-}" != "--legacy" ]; then
  make sense-check
  echo "본선 환경 준비 완료. 대화 화면은 make sense-app으로 열어요."
  exit 0
fi
[ -f .env ] || cp .env.example .env
.venv/bin/python scripts/check_env.py || true
.venv/bin/python scripts/run_pipeline.py
.venv/bin/python -m pytest -q tests
echo ""
echo "준비 완료. 화면: .venv/bin/python -m streamlit run app.py"

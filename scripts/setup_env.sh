#!/usr/bin/env bash
# 본선 환경 설치. 이전 모의 과제팩은 --legacy로 준비한다.
set -euo pipefail
cd "$(dirname "$0")/.."
case "${1:-}" in
  ""|--legacy) ;;
  *) echo "사용법: bash scripts/setup_env.sh [--legacy]" >&2; exit 2 ;;
esac
PY=${PYTHON:-python3}
if [ -x .venv/bin/python ]; then PY=.venv/bin/python; fi
"$PY" -c 'import sys; assert sys.version_info >= (3, 11), f"Python 3.11 이상이 필요해요(지금 {sys.version.split()[0]}). brew install python@3.12"'
[ -d .venv ] || "$PY" -m venv .venv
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

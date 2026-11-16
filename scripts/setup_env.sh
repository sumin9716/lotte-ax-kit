#!/usr/bin/env bash
# 맥북에서 한 번 실행: 가상환경 → 패키지 → 환경 점검 → 모의 실행 → 테스트
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PYTHON:-python3}
"$PY" -c 'import sys; assert sys.version_info >= (3, 11), f"Python 3.11 이상이 필요해요(지금 {sys.version.split()[0]}). brew install python@3.12"'
[ -d .venv ] || "$PY" -m venv .venv
.venv/bin/python -m pip install --upgrade pip -q
.venv/bin/python -m pip install -r requirements.txt -q
[ -f .env ] || cp .env.example .env
.venv/bin/python scripts/check_env.py || true
.venv/bin/python scripts/run_pipeline.py
.venv/bin/python -m pytest -q tests
echo ""
echo "준비 완료. 화면: .venv/bin/python -m streamlit run app.py"

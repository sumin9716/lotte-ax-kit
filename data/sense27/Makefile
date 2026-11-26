PY ?= $(or $(firstword $(wildcard .venv/bin/python ../../.venv/bin/python)),python3)
WEB_PORT ?= 8502
export PYTHONPATH := src

.PHONY: check validate test accept strict demo numbers app web eval backtest regression verify
check: validate test          ## 병합 전 필수 게이트 (지금 통과한다)

validate:
	$(PY) scripts/check.py

test:
	$(PY) -m pytest -q -m "not contract"

accept:                       ## 전망과 판정의 모든 계약 검사
	$(PY) -m pytest -q -m contract

strict:                       ## 발표 전 목표: 스니펫 근거·미검증 가정·미구현 0
	$(PY) scripts/check.py --strict

demo:                         ## 한 대화에서 전망, 조건 변경, 공급 판단
	$(PY) -m sense27.cli chat "4월부터 빠른 반동 시나리오를 보여 주세요." "반동이 4월에서 7월로 늦어지면?" "발주시차가 두 달이면 지금 공급 준비를 앞당겨야 하나요?"

numbers:                      ## docs/06 데이터 노트의 숫자 다시 계산
	$(PY) scripts/signal_checks.py data/series

app:
	$(PY) -m streamlit run ui/app.py

web:                         ## FastAPI·HTMX 화면 (로컬 단일 프로세스)
	$(PY) -m uvicorn web.app:app --host 127.0.0.1 --port $(WEB_PORT)

eval:
	$(PY) evals/run_evals.py

backtest:                      ## 과거 일본 내 생산 실적과 전망 오차 대조
	$(PY) evals/backtest_prebuy.py

regression:
	$(PY) evals/run_evals.py --cases evals/regression_questions.yaml

verify:                        ## 본선 계산 검사와 대화 평가를 순차 실행
	$(MAKE) check
	$(MAKE) accept
	$(MAKE) eval
	$(MAKE) regression

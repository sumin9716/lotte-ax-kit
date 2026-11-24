PY ?= python3
export PYTHONPATH := src

.PHONY: check validate test accept strict demo numbers
check: validate test          ## 병합 전 필수 게이트 (지금 통과한다)

validate:
	$(PY) scripts/check.py

test:
	$(PY) -m pytest -q -m "not contract"

accept:                       ## 합격 기준: ① 전망 엔진, ② 판정 도구 (구현 전에는 실패한다)
	$(PY) -m pytest -q -m contract

strict:                       ## 발표 전 목표: 스니펫 근거·미검증 가정·미구현 0
	$(PY) scripts/check.py --strict

demo:                         ## LLM 없이 조회 도구 출력 확인
	$(PY) -m sense27.cli signals
	$(PY) -m sense27.cli signals --as-of 2026-07
	$(PY) -m sense27.cli scenarios
	$(PY) -m sense27.cli evidence "" --stance counter

numbers:                      ## docs/06 데이터 노트의 숫자 다시 계산
	$(PY) scripts/signal_checks.py data/series

PY ?= .venv/bin/python
.PHONY: setup setup-legacy check run app app-legacy test smoke indicators connect
.PHONY: sense-check sense-accept sense-strict sense-demo sense-app sense-web sense-eval sense-backtest sense-regression sense-verify
setup:      ## 본선 가상환경과 저장 자료 검사
	bash scripts/setup_env.sh
setup-legacy: ## 고객별 단기 예측 모의 과제팩 준비
	bash scripts/setup_env.sh --legacy
check:      ## 환경 점검(패키지, 키, 네트워크)
	$(PY) scripts/check_env.py
run:        ## 고객별 단기 예측 모의 파이프라인 실행
	$(PY) scripts/run_pipeline.py $(if $(ADAPTER),--adapter $(ADAPTER)) $(if $(RAW),--raw $(RAW)) $(if $(ORIGIN),--origin $(ORIGIN))
app: sense-app   ## 2027년 본선 대화 화면
app-legacy:      ## 기존 모의 판매 예측 화면
	$(PY) -m streamlit run app.py
test:       ## 점검 테스트
	$(PY) -m pytest -q tests
smoke:      ## API 키로 실제 모델 호출 시험
	$(PY) scripts/smoke_llm.py
indicators: ## 외부 지표(FRED) 미리 받기
	$(PY) scripts/fetch_indicators.py fred
connect:    ## Claude Code ↔ Codex 연결(Codex CLI·로그인 확인·플러그인)
	bash scripts/connect_codex.sh --install

# 본선 SENSE-27. PY는 루트에서 해석한 뒤 하위 make에 전달한다.
sense-check sense-accept sense-strict sense-demo sense-app sense-web sense-eval sense-backtest sense-regression sense-verify:
	$(MAKE) -C data/sense27 PY="$(if $(findstring /,$(PY)),$(abspath $(PY)),$(PY))" $(@:sense-%=%)

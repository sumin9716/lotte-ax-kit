PY ?= .venv/bin/python
.PHONY: setup check run app test smoke indicators connect
setup:      ## 가상환경 만들고 패키지 설치
	bash scripts/setup_env.sh
check:      ## 환경 점검(패키지, 키, 네트워크)
	$(PY) scripts/check_env.py
run:        ## 모의 과제팩으로 전체 실행(본선: make run RAW=data/raw ADAPTER=adapters.contest)
	$(PY) scripts/run_pipeline.py $(if $(ADAPTER),--adapter $(ADAPTER)) $(if $(RAW),--raw $(RAW)) $(if $(ORIGIN),--origin $(ORIGIN))
app:        ## 화면 띄우기
	$(PY) -m streamlit run app.py
test:       ## 점검 테스트
	$(PY) -m pytest -q tests
smoke:      ## API 키로 실제 모델 호출 시험
	$(PY) scripts/smoke_llm.py
indicators: ## 외부 지표(FRED) 미리 받기
	$(PY) scripts/fetch_indicators.py fred
connect:    ## Claude Code ↔ Codex 연결(Codex CLI·로그인 확인·플러그인)
	bash scripts/connect_codex.sh --install

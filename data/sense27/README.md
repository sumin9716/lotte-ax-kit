# SENSE-27 킷 v2

LOTTE AX Challenge 2026 본선 — 롯데케미칼 첨단소재 「2027 수요예측 및 사업 기회 탐색」 공개 정보 기반 AI Agent.

**핵심 질문** — 2027년 일본 에어컨 시장의 선구매와 그 뒤 반동에 따라, 롯데케미칼은 언제 ABS 공급 준비를 앞당기고 언제 준비 물량을 줄여야 하는가?
① 전망과 ② 판단으로 나눈 전체 문장과 선정 이유는 `docs/02_주제선정.md`.

## 실행

저장소 루트에서 `make setup`으로 의존성을 설치하고, `make sense-app`으로 대화 화면을 열어요. 기본 모드는 저장된 공개 통계와 근거 카드를 사용해 오프라인으로 계산해요. 화면에서 OpenAI를 선택하면 서버에 설정한 API 키와 모델을 사용해요. 같은 네트워크의 다른 기기에서 접속하지 못하게 하려면 `STREAMLIT_SERVER_ADDRESS=localhost make sense-app`으로 열어요. Claude Code Max는 이 프로젝트를 개발하고 검토하는 세션이에요.

| 본선 폴더에서 실행 | 확인할 내용 |
|---|---|
| `make check` | 데이터 정합성, 기본 동작과 회귀 검사, 채점기 자체 검사 |
| `make accept` | 2027년 월별 전망 27개와 공급 판단 14개 계약 |
| `make demo` | 전망 예제: 같은 대화에서 전망 → 반동 시점 변경 → 발주시차를 반영한 판단 |
| `make app` | 대화 화면. 새 질문의 답변 한 건을 본문에, 이전 답변은 사이드바 '대화 기록'에 보여 줘요. 판정 첫 문단에 발주월·판정·평균지수와 발주시차·판정 폭·앞당김 기준선이 나와요 |
| `make eval`, `make regression` | 골든 16문항과 회귀 63문항에서 턴마다 호출 인자, 시나리오 행별 수치와 판정, 인용을 도구 출력과 대조하는 오프라인 평가 |
| `make verify` | 정합성·회귀 테스트, 계약 테스트, 골든 질문, 시연 회귀 질문을 순차 실행 |
| `make backtest` | 지난 일본 내 생산 실적과 조건부 전망·평년·전년 동월의 오차 비교 |
| `make strict` | 원문 확인 정도와 미검증 가정 등 발표할 때 밝혀야 할 항목 |
| `make numbers` | 저장한 통계에서 데이터 노트의 수치를 다시 계산 |

이 하위 폴더만 따로 쓰는 환경은 `python -m pip install -e ".[dev,app]"`로 설치해요. 개별 명령은 아래처럼 실행해요.

```sh
PYTHONPATH=src python -m sense27.cli signals --as-of 2026-07
PYTHONPATH=src python -m sense27.cli forecast B_fast_from_april --lead 2
PYTHONPATH=src python -m sense27.cli judge --lead 2
PYTHONPATH=src python -m sense27.cli chat "4월부터 빠른 반동이면?" "반동이 7월로 늦어지면?"
python evals/run_evals.py --cases evals/regression_questions.yaml
```

## 무엇을 판단할 수 있나요

공개 통계의 계산 범위는 일본 내 4.0kW 이하 분리형 에어컨 실내기예요. 네 시나리오가 2027년 생산을 어떻게 바꾸는지 비교하고, 사용자가 준 발주시차에 따라 공급 준비 판단을 계산해요. 대당 ABS 사용량까지 주면 일본 내 생산에 연동된 소재량으로 환산해요. 고객별 발주와 롯데케미칼의 공급 점유율은 공개 통계에서 확인할 수 없어요.

과거 시점 질문에는 실적 귀속월과 공표 시차를 반영한 발주월을 표시해요. 과거 통계는 저장한 판본으로 다시 계산해요. 추후 개정 전의 값은 별도로 보관하지 않았어요. 실적 조회·조건부 전망·사업 판단은 각각 데이터 범위와 가정이 달라요. [가정과 결정 기록](docs/DECISIONS.md) · [원문과 출처 간 차이](docs/conflicts.md)

## 구현과 검증

| 위치 | 역할 |
|---|---|
| `src/sense27/series.py`, `baseline.py`, `signals.py` | 공개 통계, 동월 기준선과 과거 검증, 시점별 시장 신호 |
| `forecast.py`, `judge.py`, `scenarios.py` | 조건 변경과 월별 전망, 현재 판단과 과거 재생 |
| `agent_app.py`, `tools.py`, `ui/app.py` | 대화 상태, 도구 호출과 결과 표시 |
| `data/evidence/`, `data/series/`, `data/scenarios/` | 출처와 기간, 원시 시계열, 공개한 가정 |
| `tests/`, `evals/` | 계산과 날짜·근거 회귀, 다회차 답변 평가 |
| `docs/ai_usage_log.md`, `docs/eval_report.md`, `docs/05_시연_발표.md` | 독립 검증 기록, 검사 결과와 알려진 한계, 발표 PPTX·PDF 대체본·발표자 노트·예상 질문 |

본선은 상위 저장소에서 버전을 관리해요. 팀 시작은 루트에서 `bash scripts/team.sh`, 시작 설정만 확인할 때는 `bash scripts/team.sh --dry-run`을 사용해요.

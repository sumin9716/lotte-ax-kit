# SENSE-27 킷 v2

LOTTE AX Challenge 2026 본선 — 롯데케미칼 첨단소재 「2027 수요예측 및 사업 기회 탐색」 공개 정보 기반 AI Agent.

**핵심 질문** — 2027년 일본 에어컨 시장의 선구매와 그 뒤 반동에 따라, 롯데케미칼은 언제 ABS 공급 준비를 앞당기고 언제 준비 물량을 줄여야 하는가?
① 전망과 ② 판단으로 나눈 전체 문장과 선정 이유는 `docs/02_주제선정.md`.

## 지금 들어 있는 것과 없는 것

| 있음 (`make check` 통과) | 없음 (Codex가 만들 것) |
|---|---|
| 수집한 공개 통계 7종과 다시 받는 스크립트 | **① 전망 엔진** `forecast.py` — 명세와 합격 기준 27개만 있음 |
| 통계 조회, 평년 기준선과 백테스트, 관측 신호 요약(과거 시점 재생 포함) | **② 판정 도구** `judge.py` — 명세와 합격 기준 14개만 있음 |
| 근거 카드 35건. 통계에서 계산한 17건은 테스트가 값을 다시 계산 | 근거 2회 검증(11건이 스니펫 확인 단계) |
| 시나리오 4개, 가정 7개(전부 미검증으로 표기) | 가정 값 확정(`docs/DECISIONS.md` D-01~D-07) |
| 도구 11개와 함수 호출용 스키마, 명령줄 | LLM 연결(`agent_app.py`), 채팅 UI |
| 런타임 시스템 프롬프트, 골든 질문 16개, Codex 에이전트 정의 7개 | 평가 채점기, 발표 자료 |

**모델은 들어 있지 않다.** 전망·판정 도구를 부르면 미구현 오류가 돌아온다. `make accept`가 전부 통과하면 구현이 끝난 것이다.
합격 기준 테스트는 참조 구현으로 검증하지 않았다(`docs/DECISIONS.md` D-07).

## 바로 실행

```bash
pip install -r requirements.txt
make check                      # 정합성 + 지금 통과해야 하는 테스트
make demo                       # LLM 없이 관측 신호, 시나리오, 반대 근거 출력
make accept                     # ①·② 합격 기준 (구현 전에는 실패)
make strict                     # 남은 검증 부채 목록
make numbers                    # 데이터 노트의 숫자 다시 계산
PYTHONPATH=src python -m sense27.cli signals --as-of 2026-07
PYTHONPATH=src python -m sense27.cli series jp_imports --start 2026-06 --partner China
```

`make`가 없는 환경(Windows 등)에서는 `pip install -e ".[dev]"` 뒤에 `python scripts/check.py`, `python -m pytest -q -m "not contract"`, `sense27 signals`를 쓴다.

## 구조

```
AGENTS.md                      Codex 작업 규칙
.codex/agents/*.toml           서브에이전트 정의 (구현·심판·조사·반대 근거·검증·통합·레드팀)
docs/01~06                     요구사항, 주제, 아키텍처와 계산 명세, 오케스트레이션, 시연·발표, 데이터 노트
docs/DECISIONS.md              게이트에서 정할 것
docs/ai_usage_log.md           AI 활용 기록 (1차 평가 자료)
data/series/*.csv              수집한 공개 통계
data/scenarios/*.yaml          시나리오와 가정
data/evidence/*.jsonl          근거 카드 정본 (inbox/는 조사 에이전트 작업 공간)
data/calendar/events_2027.yaml 2027 규제·휴일·성수기
src/sense27/series.py          통계 조회
src/sense27/baseline.py        평년 기준선, 백테스트, 잡음 분포
src/sense27/signals.py         관측 신호 요약
src/sense27/scenarios.py       시나리오 읽기·검증·조건 변경
src/sense27/forecast.py        ① 전망 엔진 (미구현, 계약만)
src/sense27/judge.py           ② 판정 도구 (미구현, 계약만)
src/sense27/evidence.py        근거 로딩·검증·검색
src/sense27/tools.py           Agent 도구 11개 + TOOL_SPECS + dispatch
src/sense27/cli.py             명령줄 (비상 시연 수단)
tests/test_data.py             지금 통과하는 테스트
tests/contract/                합격 기준 (make accept)
prompts/system_prompt.md       런타임 Agent 지침
evals/golden_questions.yaml    답변 채점용 질문
scripts/                       게이트, 수집·집계 스크립트
```

## 시작 순서

1. `docs/04_Codex_오케스트레이션.md` 2절대로 저장소와 worktree를 만든다.
2. 본선에서 쓸 수 있는 API 키·모델을 확인한다(런타임 선택에 필요).
3. R1 프롬프트 셋(S1 엔진, S3 근거, S4·S5 런타임·채점기)을 동시에 시작한다.
4. R1이 끝나면 `docs/04` 6절의 출력물만 가지고 G1을 한다.

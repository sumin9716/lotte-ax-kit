# SENSE-27 — 에이전트 작업 규칙

LOTTE AX Challenge 2026 본선 과제(롯데케미칼 첨단소재 「2027 수요예측 및 사업 기회 탐색」)용 AI Agent.
주제는 **2027년 일본 에어컨 선구매와 그 뒤 반동, ABS 공급 준비 시점**이다. 공개 통계로 2027년 일본 내 월별 생산을 전망하고(①), 최근 실적으로 지금의 공급 판단을 낸다(②).
1차 평가는 11월 25일 오전이다. **끝까지 동작하는 것**이 기능 추가보다 우선이다.

먼저 읽을 것: `docs/02_주제선정.md` → `docs/03_아키텍처.md` → `docs/04_Codex_오케스트레이션.md` → 자기 세션의 프롬프트

## 절대 규칙

1. **근거 없는 숫자를 사실처럼 쓰지 않는다.** 출처를 못 찾은 값은 가정으로 남긴다. 가정을 남기는 것은 실패가 아니다. 지어낸 출처, 열어 보지 않은 URL, 기억으로 쓴 수치가 실패다.
2. **통계 값을 코드에 적지 않는다.** 숫자는 `series` / `baseline` / `signals` / `scenarios` 모듈에서만 가져온다.
3. **LLM은 계산하지 않는다.** 답변의 숫자는 도구 출력에서만 나온다.
4. **회사 내부 정보를 추정하지 않는다.** 발주시차, 대당 ABS 사용량, 점유율, 판매량, 고객명에 기본값을 넣지 않는다(테스트가 막는다).
5. **구분되지 않는 것을 구분된 것처럼 말하지 않는다.** 반동의 여부·시점·속도는 2027년 4월 이후 실적 전에는 알 수 없다.
6. **합격 기준과 가정 값은 고치지 않는다.** `tests/contract/`와 `data/scenarios/`가 틀렸다고 판단하면 `docs/DECISIONS.md`에 근거와 함께 적고 넘긴다.
7. **소유 경로 밖을 수정하지 않는다.** 표는 `docs/03_아키텍처.md` 7절.
8. **병합 전 `make check`.** 실패 상태로 병합하지 않는다.

## 구현 (S1, S2)

- 함수 이름·인자·반환 키는 `forecast.py`, `judge.py`의 docstring이 정본이다. 다른 세션이 이미 쓰고 있다.
- 결정적으로 만든다. 난수, 현재 시각, 네트워크를 쓰지 않는다.
- 같은 명세를 여러 에이전트가 따로 구현하고 출력을 대조한다. 다른 구현을 보고 맞추지 않는다. 출력이 다르면 명세가 모호한 것이므로 `docs/DECISIONS.md`에 적는다.
- 추가 테스트는 `tests/test_forecast_*.py`, `tests/test_judge_*.py`에 쓴다(계약 표시 없이).

## 근거 카드 (S3)

- 조사 에이전트는 `data/evidence/inbox/<질문>__<에이전트>__r<라운드>.jsonl`에만 쓴다. 정본(`data/evidence/japan_rac.jsonl`)은 통합 에이전트만 고친다.
- 스키마는 `data/evidence/schema.json`. id 대역은 `docs/04_Codex_오케스트레이션.md` 2절.
- 직접 연 페이지에서만 만든다. `claim_ko`는 원문을 베끼지 말고 다시 쓴다. `quote`는 15단어 미만 한 구절만.
- `kind`: FACT(통계·규정·회사 발표로 확인된 것) / ESTIMATE(제3자 전망, 회사 가이던스) / ASSUMPTION(우리 가정)
- `stance`: support / counter / context. 기준은 "선구매가 일본 내 생산과 ABS 수요를 끌어올린 뒤 반동으로 줄인다"는 가설이다.
- `period`에 수치의 기준 시점을 반드시 적는다. 일본 회계연도(4월~이듬해 3월)와 역년을 구분한다. 출하(판매회사 기준, 수입 포함)와 생산(일본 내)을 섞지 않는다.
- 통계에서 계산한 값으로 카드를 만들면 `tests/test_data.py`의 `RECOMPUTE` 표에 재계산 식을 함께 넣는다.
- 출처끼리 다르면 하나를 고르지 말고 둘 다 카드로 만들고 `docs/conflicts.md`에 적는다.
- 통계에 새 달이 들어오면: `data/series/` CSV 갱신 → `make check`에서 깨지는 기대값과 카드 값을 함께 고침 → digest에 기록.

## 인터페이스 변경 절차

`forecast` / `judge` 함수, `tools.TOOL_SPECS`, 카드 스키마를 바꾸려면: ① `docs/DECISIONS.md`에 이유를 적고 ② 게이트에서 승인받은 뒤 ③ 테스트와 `docs/03_아키텍처.md`를 함께 고치고 ④ 커밋 메시지에 `[interface]`를 표시한다.

## 서브에이전트 사용

- 병렬 가능한 일은 서브에이전트로 나눈다. 정의는 `.codex/agents/`: `engine_builder`, `diff_referee`, `evidence_scout`, `counter_scout`, `evidence_verifier`, `consolidator`, `red_team`. 그 밖의 구현은 기본 `worker`.
- 검증 에이전트는 자기가 만든 것을 검증하지 않는다.
- 부모 세션은 모든 서브에이전트가 끝날 때까지 기다린 뒤 결과를 표로 요약한다.

## 명령

```bash
pip install -r requirements.txt
make check        # 정합성 검사 + 지금 통과해야 하는 테스트 (병합 전 필수)
make accept       # 합격 기준: ① 전망 엔진, ② 판정 도구
make strict       # 남은 검증 부채 (발표 전 0이 목표)
make demo         # LLM 없이 조회 도구 출력 확인
make numbers      # 데이터 노트의 숫자 다시 계산
PYTHONPATH=src python -m sense27.cli tool observed_signals '{"as_of": "2026-07"}'
```

## 기록

`docs/ai_usage_log.md`에 라운드마다 남긴다: 띄운 에이전트 수와 역할, 통과·반려 수, 구현 간 차이 건수, 바뀐 가정, `make strict` 잔여 항목. 이 기록이 1차 평가의 "AI 활용 과정" 자료가 된다.

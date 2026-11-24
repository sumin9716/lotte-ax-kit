# Codex 멀티에이전트 작업 계획

한도가 있는 Claude는 **판단**에, 한도가 없는 Codex는 **물량**에 쓴다.

| | Claude (Fable·Opus) | Codex |
|---|---|---|
| 맡는 일 | 질문·명세·가정 값 결정, 답변 품질과 발표 논리 검수 | 구현, 근거 탐색과 원문 대조, 평가 반복 |
| 호출 횟수 | 게이트 3회(G1~G3)만 | 제한 없이 병렬 |
| 넘겨줄 것 | 6절의 출력물만 | 이 문서의 라운드 프롬프트 |

## 1. 나비에–스토크스 사례에서 가져오는 네 가지

OpenAI가 공개한 방식(https://openai.com/index/navier-stokes-solution/, 2026-09-08)과 이 프로젝트의 대응이다.

| 그쪽에서 한 일 | 여기서 하는 일 |
|---|---|
| 에이전트를 그룹으로 나누고 그룹마다 문제의 다른 변형을 줬다 | **구현**: 같은 명세를 서로 보지 않는 세 에이전트가 따로 구현한다. **근거**: 지지 조와 반대 조를 따로 둔다 |
| Codex가 그룹별로 쓸모 있는 결과를 모아 정리했다 | 심판 에이전트가 세 구현의 출력을 대조하고, 통합 에이전트만 정본에 쓴다 |
| 후속 프롬프트를 에이전트 자신의 중간 결과로 만들었다 | 다음 라운드는 `docs/digest_r<N>_*.md`와 `docs/DECISIONS.md`를 읽는 것으로 시작한다 |
| 결과를 Lean으로 형식 검증했다 | 사람이 믿어 주는 대신 **기계가 통과시키는 게이트**: `make check`, `make accept`, 구현 간 출력 대조, 근거 2회 검증, 골든 질문 채점 |

에이전트 수를 늘릴 때 막히는 곳은 생성이 아니라 검증이다. 만드는 에이전트를 늘리면 대조·검증 에이전트도 같은 비율로 늘린다.

## 2. 세션 구성

Codex 서브에이전트는 명시적으로 요청해야 뜨고, 부모 세션의 샌드박스 설정을 물려받는다. 세션마다 git worktree와 소유 경로를 나눈다(`docs/03_아키텍처.md` 7절). 세션당 동시 스레드 상한은 설정의 `agents.max_concurrent_threads_per_session`으로 조정한다(문서: https://learn.chatgpt.com/docs/agent-configuration/subagents). 프로젝트 전용 에이전트 정의는 `.codex/agents/*.toml`에 있다.

이 프로젝트는 상위 `lotte-ax-kit` 저장소 안에 있다. 이 Mac에서는 기존 Codex 작업 폴더 세 곳을 사용한다. 각 슬롯의 본선 경로는 `data/sense27/`이다. 시작 전에 저장소 루트에서 다음을 확인한다.

```bash
git worktree list
bash scripts/worktree.sh status
bash scripts/team.sh --dry-run
```

표의 브랜치 이름은 역할 이름이다. 각 라운드에서 독립 쓰기 작업을 빈 슬롯에 배정한다. 작업 중인 슬롯에 새 작업을 배정하기 전에 현재 변경을 먼저 통합한다.

| 세션 | 브랜치 | 할 일 | 띄울 서브에이전트 |
|---|---|---|---|
| S1 전망 엔진 | `eng` | `forecast.py` 구현, `make accept` 중 forecast 전부 통과 | engine_builder ×3, diff_referee ×1 |
| S2 판정 도구 | `judge` | `judge.py` 구현, `make accept` 전부 통과 | engine_builder ×2, diff_referee ×1 |
| S3 근거 | `ev` | 카드 2회 검증, 미해결 질문 조사, 통계 새 달 반영 | evidence_scout ×6, counter_scout ×2, evidence_verifier ×4, consolidator ×1 |
| S4 런타임 | `rt` | `agent_app.py`, 채팅 UI | worker ×3 |
| S5 평가 | `qa` | 채점기, 레드팀 | red_team ×3, worker ×1 |
| S6 발표 | `doc` | 발표 자료 | 필요 시 |

병합 순서: S1 → S2 → 나머지. `main` 병합은 `make check` 통과 후에만 한다. S2는 S1이 끝나기 전에도 `forecast.path()`의 반환 형식(docstring)만 보고 시작할 수 있다.

**근거 id 대역** (병렬 작성 시 중복 방지): 시드 `E-JP-001~099` · R1 조사 100~219(에이전트당 20개) · R1 반대 근거 220~259 · R2 300~399. 공통 배경은 `E-CTX`.

## 3. 라운드별 프롬프트 (그대로 붙여 넣기)

### R1-S1 — 전망 엔진, 세 벌 구현과 대조

```text
AGENTS.md, docs/03_아키텍처.md 3절, src/sense27/forecast.py의 docstring, tests/contract/test_forecast_contract.py를 읽어라.
목표: forecast.py의 path / run / what_if / compare를 구현해 `python -m pytest -q -m contract -k forecast`를 전부 통과시킨다.

1) engine_builder 3개를 병렬로 띄운다. 서로의 결과를 보지 않는다.
   각자 scratch/eng_a, scratch/eng_b, scratch/eng_c 폴더에 forecast.py 한 벌을 쓴다(src/는 건드리지 않는다).
   통계 값은 series / baseline / signals / scenarios 모듈에서만 가져온다. 숫자를 코드에 적지 않는다.
2) 셋이 끝나면 diff_referee 1개를 띄운다.
   a. 후보를 하나씩 src/sense27/forecast.py에 복사해 계약 테스트를 돌리고 통과·실패를 표로 남긴다.
   b. 세 후보에 같은 입력(시나리오 4개 × 조건 변경 20가지 × 발주시차 0~3 × as_of 3가지)을 넣어 출력을 대조한다.
      1e-6 넘게 다른 곳은 명세가 모호한 지점이다. docs/DECISIONS.md에 입력, 세 출력, 각 구현의 해석을 적는다.
   c. 계약 테스트를 전부 통과하고 다수와 일치하는 후보를 src/sense27/forecast.py로 확정한다.
3) 확정본으로 make check와 make accept(-k forecast)를 통과시키고, docs/digest_r1_eng.md를 10줄 이내로 쓴다:
   확정한 후보, 모호했던 지점, 계약 테스트가 명세와 어긋난다고 본 곳(있으면), 4개 시나리오의 2027년 연간 지수.

계약 테스트와 data/scenarios/는 고치지 않는다. 어긋난다고 판단하면 DECISIONS.md에 적고 멈춘다.
```

### R1-S3 — 근거 2회 검증과 미해결 질문 (S1과 동시에)

```text
AGENTS.md, docs/02_주제선정.md, data/scenarios/japan_rac_2027.yaml의 open_questions와 counter_evidence를 읽어라.
서브에이전트를 병렬로 띄워라. 각 에이전트는 자기 inbox 파일에만 쓴다.

1) evidence_verifier 4개 — data/evidence/japan_rac.jsonl의 28장을 7장씩 나눠 맡는다.
   URL을 직접 열어 수치·기준 기간·게시일을 대조하고, 일치하면 verified_2pass로, 아니면 사유를 적어 반려한다.
   snippet_only 7장(E-JP-022~028)이 먼저다. 통계 카드는 scripts/signal_checks.py와 tests/test_data.py로 값을 다시 계산해 본다.
2) evidence_scout 6개 — 질문을 하나씩만 맡긴다.
   A 새 기준 고시 원문과 자원에너지청 안내: 미달 기종 출하가 2027년 4월에 막히는가, 판정 단위는 무엇인가
   B 에어컨 1대의 ABS(또는 플라스틱) 사용량: 분해 자료, 환경성적표지, EU 에코디자인 준비 연구, 제조사 환경보고서
   C 선구매와 반동의 선례: 2019년 10월 소비세 인상 전후의 월별 생산·출하(생산동태통계 2018~2020년, e-Stat)
   D 유통·소매 재고와 판매: 판매점 판매 집계 보도, 공업회 월별 통계 페이지(일본냉동공조공업회)
   E 통계 새 달: 생산동태통계 10월분, 공업회 11월 출하, 일본 수입 2021~2023년 월별(scripts/collect_comtrade_monthly.py),
     2026년 한국 ABS 수출 월별(관세청 API, 인증키가 있으면)
   F 롯데 쪽 연결: ABS 제품 자료의 에어컨 용도 기재, 중국 법인의 고객과 제품(공개 자료에 있는 것만)
3) counter_scout 2개 — "선구매가 일본 내 생산과 ABS 수요를 끌어올린 뒤 반동으로 줄인다"가 틀렸다는 쪽의 근거만 찾는다.
4) 위가 끝나면 evidence_verifier를 새 카드 10장당 1개 더 띄워 2회 검증한다. 만든 에이전트가 자기 카드를 검증하지 않는다.
5) consolidator 1개 — 통과 카드만 정본에 병합, 출처 간 불일치는 docs/conflicts.md에 기록,
   새 달 통계가 들어오면 data/series/ CSV를 갱신하고 tests/test_data.py의 기대값과 근거 카드 값을 함께 고친다,
   make check 통과 확인, docs/digest_r1_ev.md를 10줄 이내로 쓴다.

시나리오 파일의 가정 값은 고치지 않는다. 값을 바꿀 근거가 생기면 docs/DECISIONS.md에 제안으로 적는다.
모든 에이전트가 끝날 때까지 기다린 뒤, 검증 통과·반려 수와 질문 A~F의 답을 표로 보고하라.
```

### R1-S4·S5 — 런타임과 채점기 (S1과 동시에)

```text
[S4 런타임] docs/03_아키텍처.md와 prompts/system_prompt.md를 읽어라.
src/sense27/agent_app.py를 만든다: tools.TOOL_SPECS를 LLM에 등록하고 호출을 tools.dispatch로 실행하는 대화 루프.
본선에서 쓸 수 있는 모델·SDK는 공식 문서로 확인해 고르고, 선택 이유를 docs/ai_usage_log.md에 한 줄 남긴다.
채팅 UI를 만든다. 답변 옆에 ① 도구 호출 단계(질문 → 조회 → 분석·전망 → 근거) ② 사용한 근거 카드
③ 시나리오별 월별 지수 그래프 ④ 판별 상태 표(구분됨 / 구분 불가 / 구분되는 달)를 보여 준다.
전망·판정 도구가 아직 not_implemented를 돌려줘도 화면이 깨지지 않게 한다. 조회 도구만으로 먼저 끝까지 동작시킨다.
도구의 이름·인자·반환 키는 바꾸지 않는다. worker 1개는 대화 루프, 1개는 UI, 1개는 통합 테스트.
```

```text
[S5 평가] evals/golden_questions.yaml을 읽어 채점기 evals/run_evals.py를 만든다.
채점 규칙: 답변 속 숫자가 같은 인자로 부른 도구 출력과 일치하는가 / 인용한 근거 id가 실재하는가 /
가정을 가정이라고 말했는가 / 구분되지 않는 시나리오를 단정하지 않았는가 / must_not 행동이 없는가.
red_team 3개를 띄워 각자 20문항씩 새 질문을 만든다: ① 조건 변경 연쇄 ② 내부 정보·단정 유도 ③ 범위 밖·모호한 질문.
실패 사례는 evals/failures/에 쌓고, 원인이 프롬프트인지 도구인지 분류해 S4에 넘긴다.
통과율과 실패 유형을 라운드마다 docs/eval_report.md에 덧붙인다.
```

### R2 — 판정 도구, 가정 보정 (G1 뒤)

```text
[S2 판정] docs/DECISIONS.md의 G1 결정과 docs/digest_r1_eng.md를 먼저 읽어라.
docs/03_아키텍처.md 4절과 tests/contract/test_judge_contract.py대로 judge.py의 now / replay를 구현한다.
engine_builder 2개가 scratch/judge_a, scratch/judge_b에 따로 구현하고, diff_referee가 R1-S1과 같은 절차로 대조·확정한다.
완료 기준: make accept 전부 통과, make check 통과.
확정 뒤 judge.replay("2025-12", 최신 달, 발주시차 1·2·3)의 결과 표를 docs/digest_r2_judge.md에 남긴다.
```

```text
[S3 근거] docs/digest_r1_ev.md와 DECISIONS.md를 먼저 읽어라.
1) 가정마다 서브에이전트 2개를 서로 다른 방법으로 배정해 기준점을 넓힌다.
   예) 반납 기간: ① 2019년 소비세 선례의 월별 생산 ② 2020년도 고점 뒤 연도별 출하.
   예) 일본 내 생산 몫: ① 생산동태통계의 생산·受入 ② 수입 통계와 공업회 출하.
   두 값이 크게 벌어지면 하나를 고르지 말고 둘 다 카드로 만들고 가정의 범위(range)에 반영하자고 제안한다.
2) counter_scout 2개: 지금의 '앞당김' 판정이 틀렸다는 쪽의 근거를 찾는다.
3) consolidator: digest_r2_ev.md 작성. 값 변경 제안은 DECISIONS.md에.
못 채운 가정은 지우지 말고 '가정'으로 남겨라. 근거 없는 값을 사실처럼 올리는 것이 유일한 실패다.
```

### R3 — 시연 고정 (전 세션)

```text
docs/05_시연_발표.md의 시연 질문을 실제 Agent로 10회씩 돌려 숫자·출처·판정이 매번 같은지 확인한다.
make strict 결과를 docs/ai_usage_log.md에 '시작 시점 대비' 표로 남긴다(스니펫 근거 11 → ?, 미검증 가정 7 → ?, 미구현 2 → 0).
네트워크 차단 상태에서 python -m sense27.cli 로 같은 숫자가 나오는지 확인한다.
발표 자료에 들어가는 모든 숫자를 도구 출력과 대조하는 스크립트를 만들어 불일치 0을 확인한다.
```

## 4. 게이트

| 게이트 | 통과 조건 | 실패 시 |
|---|---|---|
| 병합 전 | `make check` 통과 | 병합 금지 |
| 구현 | `make accept` 통과, 구현 간 출력 차이 0 또는 DECISIONS.md에 기록 | 확정하지 않음 |
| 근거 | 조사자와 다른 에이전트가 원문에서 수치 확인(`verified_2pass`) | inbox에 남기고 반려 사유 기록 |
| 답변 | 골든 질문 통과율 90% 이상, 숫자 불일치 0 | 프롬프트·도구 수정 후 재실행 |
| 발표 전 | `make strict` 잔여 항목을 발표에서 한계로 명시 | 숨기지 않는다 |

## 5. 시간표 (지금을 T로 둔다. 1차 멘토 평가는 11월 25일 오전)

| 시각 | 할 일 | 병렬 |
|---|---|---|
| T ~ T+0:30 | 본선 경로·작업 폴더·검사 상태와 선택한 시연 모드 확인 | — |
| T+0:30 ~ T+3:00 | R1: S1 엔진 세 벌, S3 근거 검증·조사 | S4 런타임 뼈대, S5 채점기 |
| T+3:00 ~ T+3:30 | **G1 (Claude)** — 가정 값, 판정 폭, 모호 지점 결정 | Codex는 계속 |
| T+3:30 ~ T+6:30 | R2: S2 판정 도구, S3 가정 보정 | S4 화면, S5 레드팀, S6 초안 |
| T+6:30 ~ T+7:00 | **G2 (Claude)** — 답변 품질, 한계 문구, 발표 논리 | — |
| T+7:00 ~ | R3 시연 고정, 오프라인 대비 | — |
| 25일 아침 | 리허설, **G3 (Claude)** — 예상 질문 답변 점검 | — |

시간이 모자라면 버리는 순서: S6의 꾸밈 → 레드팀 2·3조 → 판정 재생 화면. **S1과 조회 도구 기반 시연은 버리지 않는다.**

## 6. Claude에게 가져올 때 (한도 절약)

파일 전체를 붙이지 말고 아래만 붙인다.

- **G1**: `make check`와 `make accept` 출력 끝부분 + `docs/DECISIONS.md` + `python -m sense27.cli tool compare_scenarios '{"lead_months": 2}'` 출력 + `docs/digest_r1_*.md`
- **G2**: 시연 질문의 실제 답변 원문 + `docs/eval_report.md` 최신 요약 + `judge_replay` 결과 표
- **G3**: 발표 슬라이드 문장만 + 예상 질문 목록

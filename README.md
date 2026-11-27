# 롯데 AX 챌린지 첨단소재 수요예측

## 2027년 본선 SENSE-27

일본의 가정용 에어컨 생산과 수입 통계를 조회하고, 선구매와 반동 시나리오를 바꿔 ABS 공급 준비 시점을 살펴보는 프로젝트예요. 소스·데이터·근거 카드는 [SENSE-27](data/sense27/README.md)에 있어요. [본선 과제 요약](docs/ref/본선_과제_요약.md)에서 과제를 어떻게 이해했는지 확인할 수 있어요.

루트에서 `make setup`으로 환경을 준비하고 `make app`으로 본선 대화 화면을 열어요. `make sense-check`는 통계·근거 검증, `make sense-accept`는 전망·판정 계약, `make sense-eval`은 골든 질문 평가, `make sense-backtest`는 일본 내 생산 실적과 전망 오차를 대조해요. [인계 검증 결과](data/sense27/docs/eval_report.md) · [8분 발표 대본과 5장 90초 앱 시연](data/sense27/docs/05_시연_발표.md)

개발팀은 저장소 루트에서 `bash scripts/team.sh tmux`로 열어요. Claude 리드 1명과 독립 Codex 팀원 6명(전망·판정·근거·런타임·평가·발표)이 각자 작업을 이어가요. 시작 전에 구성을 확인하려면 `bash scripts/team.sh --dry-run`을 써요. [팀 운영과 작업 배정](data/sense27/docs/04_Codex_오케스트레이션.md)

본선 앱에서 국가·지역과 분석 품목을 차례로 선택해요. 현재 ‘일본 → 가정용 에어컨’에서 발주시차를 입력하면 시나리오별 공급 준비 판정과 근거를 확인하고, 답변을 PDF 구매 검토 보고서로 내려받을 수 있어요. `.env`에 Anthropic API 키가 있으면 이 분석은 Claude Opus 5.5로 열려요.

## 고객별 단기 예측 모의 과제팩

본선 당일 폴더째 열어 바로 쓰는 키트예요. 자료를 표준 테이블로 바꾸는 **어댑터**만 새로 쓰면
예측(사다리) → 과거 검증 → P10~P90 구간 → 경고 → 영업 FCST 보정 → Agent → 화면 → 제출 파일까지 한 번에 돌아가요.
도구에 묶이지 않게 만들어 Claude Code·Codex·Cursor 어디서 열어도 같은 지침(CLAUDE.md = AGENTS.md)을 읽어요.

## 처음 한 번 (맥북)
```bash
cd lotte-ax-kit
bash scripts/setup_env.sh --legacy  # 모의 과제팩 실행과 테스트
# .env 에 OPENAI_API_KEY (또는 ANTHROPIC_API_KEY) 넣기
.venv/bin/python scripts/smoke_llm.py      # 실제 모델로 도구 호출 한 바퀴 시험
.venv/bin/python -m streamlit run app.py   # 화면
bash scripts/connect_codex.sh --install    # Claude Code ↔ Codex 연결(Codex CLI·로그인·OpenAI 공식 플러그인)
```
`make setup-legacy`, `make run`, `make app-legacy`, `make test`로도 실행할 수 있어요.

## 모의 과제팩 실행 순서
1. 받은 자료를 `data/raw/`에 그대로 복사 → `python -m kit.profile data/raw outputs/profile.md`
2. `cp adapters/contest_template.py adapters/contest.py` → 파일·열 이름 채우기 (docs/06_어댑터_작성법.md)
3. `python scripts/run_pipeline.py --adapter adapters.contest --raw data/raw [--origin 2026-10] [--keys 예측단위,제품군]`
4. `streamlit run app.py` → 개요·예측·경고/승인·Agent·자료 탭 확인
5. 발표는 docs/03_발표_뼈대.md, 숫자는 outputs/report.md에서

Claude Code 안에서 Codex를 부를 수 있어요: `/codex:review`(리뷰) · `/codex:adversarial-review`(반론 리뷰) · `/codex:rescue`(위임) · `/codex:transfer`(Codex 창으로 이어 가기). 연결 방법과 쓰는 때는 docs/07_클로드_코덱스_연결.md.

## Claude Code 스킬 (키트 폴더에서 claude를 열면 바로 보여요)
| 때 | 스킬 | 하는 일 |
|---|---|---|
| 과제를 받자마자 | `/kickoff` | 제출물·평가·예측 단위·자료 대응·함정 후보를 한 장으로 |
| 자료 훑기 | `/profile-data` | 파일 형식의 의심 항목(중복·단위·날짜·문자 숫자·표기 변형) |
| 어댑터 | `/build-adapter` | 열 대응표 → adapters/contest.py → 검증 통과까지 |
| 표준 테이블 직후 | `/trap-hunt` | 업무 함정: 거래처 합병, 품목 전환, 담당자 교체, 공지 시차, 마감 전 달, 사건 없는 급변, 메모 속 기대 |
| 개선 방향 정하기 | `/error-autopsy` | 오차를 묶음·차수·사건 달·달별 편향·단계별 득실로 쪼개고 가설 제안 |
| 신호 추가 | `/add-signal` | 사다리에 한 단계 추가 → 과거 검증으로 효과 확인 |
| 코드를 바꾼 뒤 | `/leak-test` | 원점 뒤 자료를 흔들어 미래 정보 누출을 자동 시험(음성·양성 대조) |
| Agent를 고친 뒤 | `/agent-eval` | 질문 9개(없는 대상·지시 주입 포함)로 도구 선택·숫자 근거·시간 평가 |
| 단계가 끝날 때 | `/checkpoint` | 테스트 → STATUS.md → 커밋 (→ `/codex:review` 권유) |
| 발표 준비 | `/impact-calc` · `/deck-figures` | 안전재고·운전자본 추정(가정 명시) · 슬라이드용 그림 4장 |
| 제출·시연 직전 | `/submit-check` · `/demo-check` | 제출 파일을 양식과 대조 · 시연 환경 점검 |

`/build-adapter`·`/checkpoint`·`/kickoff`·`/demo-check`는 직접 불러야 실행돼요. 나머지는 요청 내용에 맞으면 Claude가 알아서 불러요.
서브에이전트(data-profiler·backtest-verifier·agent-qa·presentation-coach)도 같이 들어 있어요. 시작 프롬프트는 prompts/00_kickoff.md.

## 들어 있는 것
| 위치 | 내용 |
|---|---|
| `kit/` | 정제·프로파일·예측 사다리·과거 검증·구간·경고·FCST 보정·외부 지표·도구·Agent |
| `adapters/mock_pack.py` | 모의 과제팩 어댑터(작성 예시) · `contest_template.py` 본선용 틀 |
| `app.py`, `.streamlit/` | 화면 |
| `scripts/` | 전체 실행, 환경 점검, 실제 모델 시험, 외부 지표 받기, 맥 설치, 스킬용 점검(함정·누출·오차 부검·제출·임팩트·Agent 평가·그림). `scripts/py`는 가상환경 파이썬 실행기 |
| `data/sample/mock_pack/` | 모의 과제팩(가상 자료) · `data/external/indicators.csv` 미리 받은 FRED 지표 |
| `docs/` | 첫 1시간 점검표, 현업 질문, 발표 뼈대, SAP 연결표, 사건 달력·공시 대조, 어댑터 작성법, Claude Code↔Codex 연결 |
| `prompts/` | Agent 시스템 프롬프트, 단계별 작업 프롬프트 |
| `.claude/` | Claude 리드의 모델·권한, 모의 과제팩용 에이전트와 스킬. `team.sh --legacy`에서 Claude 팀원 기능을 켠다. |

## 모의 과제팩으로 확인한 결과 (2026-11-16, 이 키트 그대로 실행)
| 항목 | 결과 |
|---|---|
| 과제 1 평가 기간 WAPE | 전년동월 12.8% → 계절지수 12.8% → +가격공지 10.7% → +생산계획 9.7% → +공급보정 9.0% → +수주잔량 **8.3%** (출제자 참고 해법과 같음) |
| 과제 1 구간 | 실적이 P10~P90에 든 비율 85% (목표 80% 안팎) |
| 과제 2 평가 기간 WAPE | 담당자 FCST 16.3% → 보정 **10.0%** (참고 해법과 같음), 구간 포함 70% |
| 과거 검증(18개 원점) | 전년동월 11.1% → 최종 7.3% |
| 테스트 | 15개 통과(정제, 도구 스키마, 전체 파이프라인, 도구 9종, OpenAI·Anthropic 연결부 가짜 클라이언트, 오프라인 전환, 숫자 근거 확인, 스킬용 점검 스크립트) |
| pandas | 2.2.3과 3.0.5에서 모두 실행 |

## 여기서 확인하지 못한 것
- **실제 OpenAI·Anthropic 호출**: 작성 환경에 API 키가 없어 가짜 클라이언트로만 시험했어요. 키를 넣고 `scripts/smoke_llm.py`로 꼭 확인하세요.
  모델 이름은 `.env`의 `OPENAI_MODEL`(기본 gpt-6.1-sol)·`ANTHROPIC_MODEL`(기본 claude-sonnet-5-5)로 바꿔요.
- **맥북 설치**: 리눅스에서 확인했어요. `setup_env.sh`는 맥 기본 bash로 돌도록 썼지만 첫 실행은 직접 봐 주세요.
- 외부 지표 받기(FRED 6종)는 2026-11-16에 실제로 내려받아 확인했어요.
- 11월 24일 본선 실행기는 Codex CLI 0.172.0으로 여섯 팀원의 독립 작업 폴더를 사용해요. Claude Max 로그인은 인계할 터미널에서 확인해요. Codex 플러그인의 companion 1.0.6은 모의 과제팩에서 사용해요. [본선 실행 환경과 검증 기록](data/sense27/docs/eval_report.md)

## 원칙
원본은 고치지 않는다 · 원점에 알 수 없던 정보는 쓰지 않는다 · 새 신호는 과거 검증으로 확인된 것만 남긴다 · Agent의 숫자는 도구에서만 나온다.

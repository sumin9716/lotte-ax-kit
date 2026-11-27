# 프로젝트 지침 — 첨단소재 수요예측 Agent (롯데 AX 챌린지 2026 본선)

이 파일은 Claude Code와 Codex가 함께 읽는 작업 지침이다(CLAUDE.md는 이 파일을 불러온다). 사용자와는 한국어 해요체로 말한다.

## 2026 본선 작업 위치

본선 주제는 공개 자료로 2027년 일본 가정용 에어컨의 생산을 전망하고 ABS 공급 준비 시점을 판단하는 SENSE-27이다. 본선 작업은 `data/sense27/`을 기준으로 한다. 시작할 때 `data/sense27/AGENTS.md`, `data/sense27/README.md`, `docs/ref/본선_과제_요약.md`를 읽는다. SENSE-27의 계약 테스트와 시나리오 가정 변경은 하위 프로젝트의 절차를 따른다. 루트에서 `make sense-check`, `make sense-accept`, `make sense-app`으로 실행할 수 있다. 아래 고객별 판매 예측 지침은 기존 모의 과제팩에 적용된다.

## 본선 개발팀

`bash scripts/team.sh tmux "작업"`으로 Claude 리드 1명과 독립 Codex 팀원 6명의 팀을 시작한다. S1 전망, S2 판정, S3 근거, S4 런타임, S5 평가, S6 발표가 각각 전용 작업 폴더와 대화를 유지한다. 서브에이전트 생성은 사용하지 않는다.

리드는 여섯 팀원에게 일감을 직접 배정하고, 작성자와 다른 팀원에게 재현과 검토를 맡긴 뒤 결과를 병합한다. 구현·검증의 의존성과 소유 경로에 따라 배정한다. 사용량 기준으로 팀원을 빼거나 검토를 건너뛰지 않는다. 시작과 재접속은 같은 명령을 사용한다. 팀원별 작업 배정과 결과 조회는 [본선 운영 절차](data/sense27/docs/04_Codex_오케스트레이션.md)를 따른다.

## 모의 과제팩 목표
- 받은 자료로 End Customer(또는 거래처)×제품군 월별 수요를 1~3개월 앞까지 예측하고(P10·P50·P90),
  왜 그 숫자인지 설명하고, 사람이 확인해야 할 예측을 골라 주는 Agent와 화면을 만든다.
- 평가: 비즈니스 임팩트(이해도·해결방안 적절성·현업 적용/확산) / Agent 완성도(설계·개발, 결과 정확성, 성능·안정성) / AI 이해·활용.

## 구조(바꾸기 전에 읽을 것)
```
adapters/      받은 자료 → 표준 테이블. 본선 자료는 contest_template.py를 복사해 contest.py로 만든다
kit/core.py    표준 테이블 정의(Tables), 오차 지표(wape, bias, coverage), md_table
kit/clean.py   월·숫자·단위·표기 정제 도우미 + CleaningLog
kit/io.py      인코딩·구분자·머리글 행 추정 읽기, 폴더 목록
kit/profile.py 자료 프로파일(의심 항목) → outputs/profile.md
kit/models.py  예측 사다리: 전년동월 → 최근3개월평균 → 계절지수 → +가격공지 → +생산계획 → +공급보정 → +수주잔량
kit/backtest.py  과거 여러 원점에서 다시 예측해 단계별 오차(사다리 표)
kit/intervals.py P10~P90 구간, 사건 표시, 경고
kit/fcst.py    영업 FCST 진단·편향 보정·선별 결합(FVA)
kit/indicators.py 외부 지표 as-of 처리, 선행성 점검
kit/pipeline.py  전체 실행 → outputs/
kit/store.py   표준 테이블을 SQLite 파일 하나에 저장·읽기
kit/scenario.py 가정 바꾸기(what-if): 표준 테이블 사본에 가정을 넣는다
kit/recommend.py 예측 분포 → 안전재고 → 생산·원료 구매 권고
kit/tools.py   Agent 도구(숫자는 모두 여기서 나온다)
kit/agent/     모델 연결(OpenAI Responses·Anthropic Messages·오프라인 규칙), 숫자 근거 확인
app.py         Streamlit 화면(개요·예측·경고/승인·Agent·자료)
```

## 스킬(.claude/skills)
kickoff · profile-data · build-adapter · trap-hunt · error-autopsy · add-signal · leak-test · agent-eval · checkpoint · impact-calc · deck-figures · submit-check · demo-check.
스크립트는 `scripts/py`(가상환경 파이썬)로 실행한다. 언제 무엇을 쓰는지는 docs/00_진행_절차.md의 스킬 표.

## 명령
- 전체 실행: `python scripts/run_pipeline.py` (본선: `--adapter adapters.contest --raw data/raw`)
- 화면: `streamlit run app.py` · 테스트: `python -m pytest -q tests` · 프로파일: `python -m kit.profile data/raw outputs/profile.md`
- 실제 모델 시험: `python scripts/smoke_llm.py` · 환경 점검: `python scripts/check_env.py`

## 반드시 지킬 것
1. `data/raw/`의 원본은 절대 고치지 않는다. 정제는 어댑터 코드로 하고, 단계마다 CleaningLog에 행 수·물량을 남긴다.
2. 시점 규칙(as-of): 원점에 알 수 없던 정보(미래 공지, 아직 발표 안 된 지표, 나중에 수정된 값)를 쓰지 않는다.
3. 새 신호는 사다리의 한 단계로 넣고, 과거 검증에서 오차가 줄 때만 남긴다. 숫자로 확인하지 않은 개선 주장은 하지 않는다.
4. Agent 답변의 숫자는 도구 결과에서만 나온다. 새 질문 유형이 필요하면 프롬프트가 아니라 tools.py에 도구를 추가한다.
5. 화면·보고서 문구는 현업이 읽는 한국어로 쓴다(영문 약어는 처음에 풀어 쓴다: WAPE = 물량 가중 오차율).
6. 한 번에 한 가지를 바꾸고, 바꾼 뒤에는 `pytest`와 `run_pipeline.py`로 숫자가 어떻게 변했는지 확인해 알려 준다.
7. API 키(.env)는 읽거나 출력하지 않는다. 키가 없어도 오프라인 답변으로 시연이 돌아가야 한다.

## 모의 과제팩에서 Codex와 함께 쓰기
- Claude Code에는 OpenAI Codex 플러그인을 붙여 둔다(docs/07_클로드_코덱스_연결.md). 단계가 끝나면 커밋하고 `/codex:review`로 교차 리뷰를 받는다.
- Codex(또는 Claude)의 지적은 제안이다. 반영 여부는 테스트와 과거 검증 숫자로 정한다.
- 두 도구가 같은 파일을 동시에 고치지 않는다. 오래 나눠 일할 때는 git worktree로 폴더를 나눈다.

## 자주 쓰는 판단
- 예측 단위·차수·지표는 과제문이 정한 대로. 과제문에 없으면 사용자에게 먼저 묻는다.
- 자료가 이상하면(중복, 단위 혼재, 코드 변경, 합병, 반품) 고치기 전에 무엇을 어떻게 바꿀지 표로 보여 준다.
- 비고·메모 같은 글은 규칙으로 옮길 때 근거 문장을 코드 주석에 남긴다(adapters/mock_pack.py의 RAMPS 참고).
- 스펙·점유율 표가 '지금 기준' 한 벌뿐이면 과거 원점에도 미래의 스펙 변경이 보인다(작은 누출). 변경을 언제 알았는지
  알 수 있으면 spec에 등록월 열을 넣는다(원점 뒤에 등록된 행은 자동으로 빠진다). 모르면 발표에서 한계로 밝힌다.

## 참고 문서(docs/ref)
- `docs/ref/과제_해결방안.md`: 예선 제출 해결방안(D-SENSE). 예측 대상(요청 납기월 순주문), 파일럿 완료 기준(WAPE 20% 이상 감소, Bias ±5%, 80% 구간 커버리지 75~85%), 시연 두 장면. 발표·화면 문구는 이 정의와 맞춘다.
- `docs/ref/본선_준비_정리.md`: 본선 기본 정보, 수요 요인, 리서치 근거, 정한 원칙.

## 모의 과제팩의 Claude 팀과 Codex 플러그인 (`--legacy`)
- 구성: 리드 1(Claude Code, Fable 5.2 · ultracode 켬, effort xhigh — .claude/settings.json의 model·ultracode·effortLevel) + 팀원 2(data-model-engineer = Fable 5.2 · app-engineer = Opus, 둘 다 effort xhigh — `.claude/agents/`의 model·effort) + Codex 최대 6(리드가 `scripts/codex.sh ... --background`로 동시에 돌림 — 파일을 고치는 Codex 3 + 리뷰·반대 관점 리뷰·조사 3. 고치는 Codex는 작업 폴더 하나에 1개만: `../lotte-ax-kit-codex`(codex)·`-codex2`(codex2)·`-codex3`(codex3), `bash scripts/worktree.sh`로 만들고 메인에서 `bash scripts/codex.sh --slot 2 task --write --background "..."`(1·2·3). `scripts/codex.sh`는 남은 메모리가 1GB보다 적으면 새 작업을 막고(`CODEX_MIN_FREE_MB`), 같은 폴더에서 Codex가 돌고 있으면 고치기를 막는다. Codex 모델은 gpt-6.2-astra, 추론은 xhigh(extra high)다. 과거 모의 구성은 하위 에이전트를 세션당 최대 8개, 깊이 3단계까지 허용했다. 현재 저장소의 `.codex/config.toml`은 중첩 에이전트 실행을 끈다. 모의 과제팩의 pytest·run_pipeline 명령은 이 Mac에서 한 번에 하나씩 돌린다. Codex 전용 창은 `bash scripts/codex_term.sh --window` — `~/.codex/config.toml`의 `model`·`model_reasoning_effort`·`[features.multi_agent_v2]`·`[agents]`, 회사 엔터프라이즈 작업공간으로 로그인 고정 — `forced_chatgpt_workspace_id`. 개인 계정으로 로그인하면 astra가 거부됨, 별도 작업 폴더).
- 시작: `bash scripts/team.sh --legacy "작업"`(한 창) · `bash scripts/team.sh tmux --legacy "작업"`(팀원별 칸). 팀은 기본 꺼짐 — 파일이 갈리는 독립 작업이 둘 이상일 때만 켠다. 어댑터와 첫 바퀴는 혼자, 마감 30분 전엔 팀 종료.
- 파일 주인: data-model-engineer = adapters/·kit/clean.py·io.py·profile.py·models.py·backtest.py·intervals.py·fcst.py·indicators.py / app-engineer = app.py·kit/tools.py·kit/agent/·prompts/·.streamlit/ / 리드 = kit/core.py·pipeline.py·tests/·지침·.claude/. 결과물은 outputs/<data|model|app>/. 커밋은 리드만.
- 품질 검사 훅: 팀원이 작업을 완료로 바꿀 때(TaskCompleted)와 쉬러 갈 때(TeammateIdle) 문법·원본 변경·어댑터·테스트를 검사(`.claude/hooks/task_gate.py`). 진행 중인 작업을 든 채 턴을 끝낼 때도 완료 검사가 돌아 막힌 횟수가 오른다. 같은 대상이 3번 막히면(1/3·2/3·3/3) 4번째에 문제가 남은 채 통과 — 3번째(마지막 차단) 메시지가 팀원에게 경고를 리드에게 SendMessage로 전하라고 시키고, 같은 내용이 `.claude/gate_warnings.log`에 남는다(리드는 커밋 전에 이 파일을 확인). 막힌 횟수는 팀(리드 세션)마다 따로 세고, 어댑터가 멈추면 멈춘 곳·오류·`data/raw`의 파일·찾은 파일 이름 패턴을 알려 준다. 끄기 `touch .claude/gate_off`.
- Codex: 사람은 `/codex:review --background`·`/codex:adversarial-review`, 리드 Claude는 같은 일을 `bash scripts/codex.sh review --background --base HEAD~1`·`bash scripts/codex.sh adversarial-review --background "관점"`로 한다(슬래시 명령은 사람만 칠 수 있음). 모델·추론 수준은 `~/.codex/config.toml`(gpt-6.2-astra · xhigh)로 고정이라 `--model`·`--effort`는 붙이지 않는다(`scripts/codex.sh`는 붙이면 막는다). 크레딧이 없으면 Codex 호출이 사용량·결제 오류로 끝나니, 그때는 교차 리뷰를 건너뛰고 리드의 pytest·과거 검증으로 대신한다. 일감은 공유 작업 목록에 올려야 품질 검사가 돈다. 팀 작업 중 `/codex:rescue`는 "고치지 말고 조사만"을 붙인다. Codex가 파일을 고치는 일은 `bash scripts/worktree.sh`로 만든 Codex 작업 폴더 3개(codex·codex2·codex3 브랜치)에서만 하고, 합치기는 팀원이 멈춘 때 리드가 한다(`bash scripts/worktree.sh status` → `git merge codex codex2 codex3`, 시작 전엔 `bash scripts/worktree.sh sync`).
- 팀 화면: `team.sh tmux --legacy`는 iTerm2가 있으면 tmux 통합 모드(`tmux -CC`, 공식 문서 권장)로, 없으면 기본 터미널(220×56)로 창을 열고 리드를 왼쪽 큰 칸(55%), 팀원을 오른쪽에 위아래로 쌓는다. 칸은 마우스로 클릭해 골라 그 팀원에게 바로 말한다. 창을 닫았으면 `scripts/attach_legacy_team.command`. tmux 없이(`team.sh --legacy "작업"`) 띄우면 한 창 안에서 ↑/↓로 팀원 고르기 · Enter 보기 · Esc 나가기 · x 멈추기 · Ctrl+T 작업 목록.
- 실시간 보기: `bash ~/agent-monitor/start.sh` → http://127.0.0.1:4820. 팀 구성도(사람별 상태·지금 하는 일·맡은 작업·고친 파일, 메시지를 받으면 카드가 반짝임), 일감 한 바퀴 중 지금 단계, 중요한 일만 모은 기록, 남은 사용량(Claude 5시간·이번 주·모델별 한도, Codex)을 보여 준다. 리드가 받은 요청마다 직접 친 것인지 추천 문장을 받아들인 것인지 표시하고, 추천 문장만으로 3번 넘게 연달아 움직이거나 그렇게 푸시되면 '확인할 것'에 띄운다. 품질 검사 훅이 결과(통과·막힘·마지막 차단·문제 남은 채 통과)를 관제판에 알린다(관제판이 꺼져 있으면 건너뜀).

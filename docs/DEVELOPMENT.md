# 개발 안내

이 저장소를 고치거나 다시 실행할 때 알아야 할 것을 모았다. 프로젝트 소개와 결과는 [README](../README.md)에 있다.

## 환경

- Python 3.11 이상. `make setup`(`scripts/setup_env.sh`)이 저장소 안에 `.venv`를 만들고 `requirements.txt`를 설치한 뒤 `make sense-check`까지 돌린다.
- `constraints.txt`는 테스트와 SENSE-27 검사를 통과한 패키지 버전이다(2026-11-27, Linux, Python 3.11). 같은 버전으로 맞추려면 `pip install -r requirements.txt -c constraints.txt`로 설치한다.
- 다른 파이썬으로 돌리려면 `make test PY=/경로/python`처럼 `PY`를 넘긴다. 루트 Makefile은 이 값을 SENSE-27 Makefile에도 넘긴다.
- API 키는 루트의 `.env`에 둔다(`.env.example` 참고). `.env`는 커밋하지 않는다. 키가 없어도 두 앱 모두 오프라인 규칙 답변으로 동작해야 한다.

## 바꾼 뒤 돌릴 검사

| 명령 | 내용 | 2026-11-27 결과 |
|---|---|---|
| `make test` | 모의 과제팩 키트: 정제, 도구 스키마, 파이프라인 전체 실행, 스크립트, 팀 실행기 | 47개 통과 |
| `make sense-check` | SENSE-27 자료 정합성(`scripts/check.py`)과 계약 외 테스트 | 통과, 582개 통과 |
| `make sense-accept` | 전망 27개·판정 14개 계약 테스트 | 41개 통과 |
| `make sense-eval` | 골든 질문 오프라인 평가 | 16/16 |
| `make sense-regression` | 시연 회귀 질문 오프라인 평가 | 63/63 |
| `make sense-verify` | 위의 check·accept·eval·regression을 차례로 실행 | |
| `make sense-backtest` | 과거 일본 내 생산 실적과 전망 오차 비교 | 표 출력 |
| `make sense-strict` | 발표 전에 밝혀야 할 검증 부채 | 미검증 가정 7개가 남아 실패로 끝난다 |

`make run`은 모의 과제팩으로 파이프라인을 돌려 `outputs/`에 예측·과거 검증·제출 파일·`report.md`를 만든다. `outputs/`는 커밋하지 않는다.

## 지켜야 할 규칙

공통
- `data/raw/`의 원본은 고치지 않는다. 정제는 어댑터 코드에서 하고, 단계마다 `CleaningLog`에 행 수와 물량을 남긴다.
- 원점(예측 시점)에 알 수 없던 정보를 쓰지 않는다. 아직 발표되지 않은 지표, 나중에 수정된 값, 원점 뒤의 공지가 여기에 든다. 예측 코드를 바꾸면 `scripts/leak_test.py`로 확인한다.
- Agent 답변의 숫자는 도구 결과에서만 나온다. 새 질문 유형이 필요하면 프롬프트가 아니라 도구(`kit/tools.py`, `data/sense27/src/sense27/tools.py`)를 추가한다.
- 화면과 보고서 문구는 현업이 읽는 한국어로 쓴다. 영문 약어는 처음 나올 때 풀어 쓴다(WAPE = 물량 가중 오차율).

모의 과제팩 키트(`kit/`, `adapters/`)
- 새 신호는 예측 사다리(`kit/models.py`)의 한 단계로 넣고, 과거 검증에서 오차가 줄 때만 남긴다.
- 본선 자료용 어댑터는 `adapters/contest_template.py`를 복사해 `adapters/contest.py`로 만든다. 비고·메모를 규칙으로 옮길 때는 근거 문장을 주석에 남긴다(`adapters/mock_pack.py`의 `RAMPS` 참고).

SENSE-27(`data/sense27/`)
- 통계 값을 코드에 적지 않는다. 숫자는 `series`·`baseline`·`signals`·`scenarios` 모듈에서 가져온다.
- 회사 내부 값(발주시차, 대당 ABS 사용량, 점유율, 판매량, 고객명)에 기본값을 두지 않는다. 테스트가 막는다.
- `tests/contract/`의 계약과 `data/scenarios/`의 가정 값은 고치지 않는다. 틀렸다고 판단하면 `docs/DECISIONS.md`에 근거와 함께 남긴다.
- `forecast`·`judge` 함수, `tools.TOOL_SPECS`, 근거 카드 스키마를 바꿀 때는 `docs/DECISIONS.md`에 이유를 적고, 테스트와 `docs/03_아키텍처.md`를 함께 고친다.
- 근거 카드(`data/evidence/*.jsonl`)는 `schema.json`을 따른다. 새 카드는 `data/evidence/inbox/`에 모은 뒤 검토를 거쳐 정본으로 옮긴다. `kind`(사실·추정·가정)와 `period`(수치의 기준 시점)를 반드시 적고, 출처끼리 다르면 둘 다 카드로 만들어 `docs/conflicts.md`에 적는다.
- 통계에 새 달이 들어오면 `data/series/` CSV를 갱신하고, `make sense-check`에서 깨지는 기대값과 카드 값을 함께 고친다.

## 개발에 쓴 도구

개발은 Claude Code 리드와 Codex 팀원을 함께 운영하는 방식으로 했다. 그 설정과 스크립트가 저장소에 함께 들어 있다.

- `AGENTS.md`(`CLAUDE.md`는 이 파일을 불러온다), `data/sense27/AGENTS.md`: 에이전트가 읽는 작업 지침
- `.claude/`: Claude Code 설정, 스킬, 하위 에이전트, 품질 검사 훅(`.claude/hooks/task_gate.py`, `tests/test_task_gate.py`가 검사한다)
- `.codex/`, `data/sense27/.codex/agents/`: Codex 설정과 역할별 에이전트
- `scripts/team.sh`, `team_mail.py`, `worktree.sh`, `codex.sh`: 팀 실행기와 작업 폴더 관리. tmux·iTerm2·osascript를 쓰는 부분은 macOS 전용이다.
- 운영 절차는 [본선 운영 절차](../data/sense27/docs/04_Codex_오케스트레이션.md), 라운드별 기록은 `data/sense27/docs/digest_r*.md`와 `docs/process/`에 있다.

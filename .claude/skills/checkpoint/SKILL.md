---
name: checkpoint
description: 지금 상태를 저장한다 — 테스트, 핵심 숫자 갱신, STATUS.md 기록, git 커밋. 맥락이 끊기거나(대화 압축, Codex로 넘기기) 실수로 망가져도 이 지점으로 돌아올 수 있게.
when_to_use: 한 단계(어댑터, 첫 바퀴, 신호 추가, 화면 완성)가 끝났을 때, 큰 수정 전, 쉬기 전. "/checkpoint", "저장해줘", "커밋".
argument-hint: "[이번 단계 한 줄 요약]"
disable-model-invocation: true
allowed-tools: Bash(scripts/py *), Bash(git status *), Bash(git diff *), Bash(git log *), Read
---
# 체크포인트

이번 단계: $ARGUMENTS

1. `scripts/py -m pytest -q tests` — 실패하면 커밋하지 말고 먼저 알린다.
2. 코드가 바뀌었는데 outputs/가 예전 것이면 `scripts/py scripts/run_pipeline.py ...`(마지막에 쓴 옵션 그대로)를 다시 돌린다.
3. `STATUS.md`를 갱신한다(없으면 만든다). 길게 쓰지 않는다.
   - 지금 상태 한 줄 / 핵심 숫자(outputs/report.md의 사다리 첫·끝 WAPE, 구간 포함률, 제출 파일 행 수) / 끝난 것 / 다음 할 일 3개 / 열린 질문
4. `git status --short`로 바뀐 파일을 보여 주고, data/raw·.env·outputs가 섞이지 않았는지 확인한 뒤
   `git add -A && git commit -m "checkpoint: <요약>"`을 실행한다(이 명령은 사용자 확인을 받는다).
5. 끝에 한 줄로 권한다: "다른 모델 리뷰가 필요하면 `/codex:review --background`".

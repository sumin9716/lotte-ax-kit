---
name: agent-eval
description: Agent를 정해 둔 질문 묶음(예측, 근거, 검증, 경고, 가정, 메모, 실적, 없는 대상, 지시 주입)으로 평가해 도구 선택·숫자 근거·응답 시간·통과율 표를 만든다.
when_to_use: Agent·도구·프롬프트를 고친 뒤, 시연 전, 실제 모델(OpenAI/Anthropic)로 바꿨을 때. "Agent 테스트", "평가 돌려줘".
argument-hint: "[offline|openai|anthropic|auto]"
allowed-tools: Bash(scripts/py *), Read
---
# Agent 평가

1. 실행: 인자("$ARGUMENTS")가 비었으면 `scripts/py scripts/eval_agent.py --provider offline`, 있으면 `--provider <그 값>`으로 실행한다. → `outputs/agent_eval.md`
2. 실패한 질문마다 원인을 나눈다.
   - 기대 도구 미사용 → 오프라인이면 `kit/agent/providers.py` 규칙, 실제 모델이면 `kit/tools.py`의 도구 설명을 고친다.
   - 근거 없는 숫자 → 도구 결과에 그 숫자(개수·합계 등)를 넣거나, 답에서 계산하지 말고 calculate 도구를 쓰게 한다.
   - 도구 오류 → 도구 코드를 고치고 tests에 사례를 추가한다.
   - 느림 → 도구 결과를 줄이거나(행 수 제한) 질문을 좁히는 안내를 넣는다.
3. 질문 묶음은 `tests/agent_cases.json`. 본선 과제에 맞는 질문(현업이 실제로 물을 것)을 3~5개 더한다. `{unit}` `{family}` `{m1}`~`{m3}`는 자동으로 채워진다.
4. 결과 표(통과율, 근거 확인율, 평균·최대 시간)는 발표 'Agent 완성도' 근거로 쓴다.

프롬프트로 숫자를 맞추려 하지 않는다. 숫자는 도구가 만든다.

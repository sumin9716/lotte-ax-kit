---
name: demo-check
description: 발표 직전 시연이 끊김 없이 되는지 점검할 때 쓴다(환경, 결과 파일, 화면, Agent 질문, 오프라인 대비).
disable-model-invocation: true
---
1. `scripts/py scripts/check_env.py` → 패키지·키·네트워크·포트.
2. outputs/run_meta.json의 생성 시각과 제출 파일이 최신 실행인지 확인.
3. `scripts/py -m pytest -q tests`, `/agent-eval`(오프라인), `/submit-check`.
4. 시연 3장면 질문(docs/03_발표_뼈대.md)을 오프라인 제공자로 실행해 숫자 근거 ✓ 확인, 키가 있으면 `scripts/py scripts/smoke_llm.py`.
5. 결과를 '항목 | 상태 | 조치' 표로 보여 준다.

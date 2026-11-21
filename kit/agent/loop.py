# -*- coding: utf-8 -*-
"""Agent 한 번의 문답: 모델 호출 → 도구 실행 → 숫자 근거 확인 → 기록."""
from __future__ import annotations

import datetime as dt
import json
import time
from pathlib import Path

from ..tools import Workspace
from .grounding import check
from .providers import OfflineProvider, make_provider

PROMPT_FILE = Path(__file__).resolve().parents[2] / "prompts" / "agent_system.md"
DEFAULT_SYSTEM = """당신은 롯데케미칼 첨단소재 수요예측 담당자를 돕는 분석 Agent입니다.
규칙:
1. 숫자는 반드시 도구 결과에서만 가져옵니다. 계산이 필요하면 calculate 도구를 씁니다. 추측한 숫자를 쓰지 않습니다.
2. 답은 한국어 해요체로, 결론 한 줄 → 근거(숫자와 출처 도구) → 확인할 점 순서로 짧게 씁니다.
3. 예측은 P50과 함께 P10~P90 구간을 말하고, 그 달에 걸린 사건(가격 공지, 공급 제약, 스펙 전환)을 밝힙니다.
4. 영업 메모는 사람의 기대일 뿐이니 숫자로 바꾸기 전에 과거 검증 결과와 함께 말합니다.
5. 자료로 답할 수 없으면 모른다고 말하고, 어떤 자료가 있으면 답할 수 있는지 알려 줍니다.
6. 최종 결정(수치 조정·승인)은 사람이 합니다. 당신은 근거와 선택지를 제시합니다."""


def system_prompt() -> str:
    try:
        return PROMPT_FILE.read_text(encoding="utf-8")
    except OSError:
        return DEFAULT_SYSTEM


class Agent:
    def __init__(self, ws: Workspace, provider=None, log_path: str | Path | None = None):
        self.ws = ws
        self.provider = provider or make_provider("auto")
        self.log_path = Path(log_path) if log_path else ws.out / "agent_log.jsonl"

    def ask(self, question: str, history: list | None = None, max_steps: int = 8) -> dict:
        t0 = time.time()
        note = ""
        try:
            answer, trace = self.provider.run(system_prompt(), history or [], question, self.ws, max_steps)
            used = self.provider
            note = getattr(used, "note", "") or ""
        except Exception as e:  # 네트워크·키 문제로 멈추지 않게 오프라인으로 넘긴다
            note = f"{getattr(self.provider, 'name', '?')} 호출 실패({type(e).__name__}: {str(e)[:120]}) → 오프라인 답변"
            used = OfflineProvider()
            answer, trace = used.run(system_prompt(), history or [], question, self.ws, max_steps)
        g = check(answer, [t["result"] for t in trace], question)
        out = {"question": question, "answer": answer, "trace": trace, "grounding": g, "provider": used.name,
               "model": getattr(used, "model", ""), "seconds": round(time.time() - t0, 1), "note": note}
        try:
            with self.log_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({**out, "trace": [{"tool": t["tool"], "args": t["args"]} for t in trace],
                                    "time": dt.datetime.now().isoformat(timespec="seconds")}, ensure_ascii=False, default=str) + "\n")
        except OSError:
            pass
        return out

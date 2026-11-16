#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""실제 API로 도구 호출 한 바퀴를 시험한다(키·모델 이름·도구 스키마 확인용). 먼저 run_pipeline.py를 실행.

    python scripts/smoke_llm.py            # 키가 있는 제공자 모두
    python scripts/smoke_llm.py openai     # 하나만
"""
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    pass

from kit.agent.loop import Agent  # noqa: E402
from kit.agent.providers import make_provider  # noqa: E402
from kit.tools import Workspace  # noqa: E402

Q = "과거 검증에서 최종 예측의 오차(WAPE)는 몇 %이고, 전년동월 방식보다 얼마나 나아졌어?"
names = sys.argv[1:] or [n for n, k in (("openai", "OPENAI_API_KEY"), ("anthropic", "ANTHROPIC_API_KEY")) if os.getenv(k)]
if not names:
    sys.exit("API 키가 없어요. .env에 OPENAI_API_KEY 또는 ANTHROPIC_API_KEY를 넣으세요.")
ws = Workspace(os.getenv("KIT_OUT", ROOT / "outputs"))
fail = 0
for n in names:
    t0 = time.time()
    try:
        prov = make_provider(n)
        r = Agent(ws, prov).ask(Q)
        tools = [t["tool"] for t in r["trace"]]
        good = r["provider"] == n and tools and r["grounding"]["grounded"]
        print(f"[{'OK' if good else '!!'}] {n} {getattr(prov, 'model', '')} · {time.time() - t0:.1f}초 · 도구 {tools} · 근거 {r['grounding']}")
        print("     " + r["answer"].replace("\n", "\n     ")[:600])
        if r["note"]:
            print("     주의:", r["note"])
        fail += not good
    except Exception as e:
        print(f"[!!] {n}: {type(e).__name__}: {e}")
        fail += 1
sys.exit(1 if fail else 0)

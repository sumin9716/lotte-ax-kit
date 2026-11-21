#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Agent 평가: 정해 둔 질문 묶음을 돌려 도구 선택·숫자 근거·응답 시간·오류를 표로 만든다.

    scripts/py scripts/eval_agent.py                      # 오프라인(규칙) 답변기
    scripts/py scripts/eval_agent.py --provider openai    # 실제 모델(.env 키 필요)
질문은 tests/agent_cases.json. {unit} {family} {m1} {m2} {m3}는 예측표에서 가장 큰 단위·제품군과 대상월로 채운다.
결과: outputs/agent_eval.md, 통과율이 기준(--min-pass)보다 낮으면 종료 코드 1.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

import pandas as pd

from _common import ROOT

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    pass

from kit.agent.loop import Agent  # noqa: E402
from kit.agent.providers import make_provider  # noqa: E402
from kit.core import md_table  # noqa: E402
from kit.tools import Workspace  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="Agent 평가")
    ap.add_argument("--provider", default="offline", choices=["offline", "openai", "anthropic", "auto"])
    ap.add_argument("--model", default=None)
    ap.add_argument("--cases", default=str(ROOT / "tests" / "agent_cases.json"))
    ap.add_argument("--out", default=os.getenv("KIT_OUT", str(ROOT / "outputs")))
    ap.add_argument("--min-pass", type=float, default=0.8)
    a = ap.parse_args()
    ws = Workspace(a.out)
    fc = ws.fc
    U = ws.keys[0]
    top = fc.groupby([U, "제품군"])["P50"].sum().idxmax()
    months = sorted(fc["대상월"].unique())
    fill = {"unit": top[0], "family": top[1], "m1": months[0], "m2": months[min(1, len(months) - 1)], "m3": months[-1]}
    cases = json.loads(Path(a.cases).read_text(encoding="utf-8"))
    agent = Agent(ws, make_provider(a.provider, a.model), log_path=Path(a.out) / "agent_eval_log.jsonl")
    rows = []
    for c in cases:
        q = c["질문"].format(**fill)
        t0 = time.time()
        try:
            r = agent.ask(q)
        except Exception as e:  # 평가 자체가 멈추지 않게
            rows.append({"질문": q, "도구": "-", "근거": "-", "초": round(time.time() - t0, 1), "통과": "✗", "이유": f"예외 {type(e).__name__}: {e}"})
            continue
        tools = [t["tool"] for t in r["trace"]]
        errs = [t["tool"] for t in r["trace"] if isinstance(t["result"], dict) and "error" in t["result"]]
        why = []
        if c["기대도구"] and not set(c["기대도구"]) & set(tools):
            why.append(f"기대 도구 {c['기대도구']} 미사용")
        if not r["grounding"]["grounded"]:
            why.append(f"근거 없는 숫자 {r['grounding']['unverified']}")
        if not r["answer"].strip():
            why.append("빈 답변")
        for s in c.get("포함", []):
            if s not in r["answer"]:
                why.append(f"'{s}' 없음")
        info = []
        if r["note"]:
            # 오프라인으로 떨어진 경우만 실패. 다른 실제 모델로 넘어가 답했으면 기록만 한다(설정 문제 알림)
            (why if r["provider"] == "offline" and a.provider != "offline" else info).append(r["note"][:60])
        rows.append({"질문": q, "도구": ", ".join(tools) or "-", "도구오류": ", ".join(errs) or "", "근거": "✓" if r["grounding"]["grounded"] else "✗",
                     "초": r["seconds"], "통과": "✓" if not why else "✗", "이유": "; ".join(why + info) or c.get("메모", "")})
    df = pd.DataFrame(rows)
    rate = (df["통과"] == "✓").mean()
    head = [f"# Agent 평가 ({agent.provider.name} {getattr(agent.provider, 'model', '')})", "",
            f"통과 {int((df['통과'] == '✓').sum())}/{len(df)} ({rate:.0%}), 숫자 근거 확인 {int((df['근거'] == '✓').sum())}/{len(df)}, "
            f"평균 {df['초'].mean():.1f}초, 최대 {df['초'].max():.1f}초", ""]
    text = "\n".join(head + [md_table(df), ""])
    Path(a.out, "agent_eval.md").write_text(text, encoding="utf-8")
    print(text)
    sys.exit(0 if rate >= a.min_pass else 1)


if __name__ == "__main__":
    main()

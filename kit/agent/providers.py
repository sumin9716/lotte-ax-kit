# -*- coding: utf-8 -*-
"""언어 모델 연결부. 같은 도구(Workspace)를 OpenAI·Anthropic·오프라인(규칙) 중 무엇으로든 쓴다.

- OpenAI: Responses API 함수 호출(function_call → function_call_output). 모델은 OPENAI_MODEL 환경 변수.
- Anthropic: Messages API 도구 사용(tool_use → tool_result). 모델은 ANTHROPIC_MODEL 환경 변수.
- 오프라인: 인터넷·키 없이도 시연이 멈추지 않도록, 질문 유형을 규칙으로 나눠 도구를 부르고 정해진 문장으로 답한다.
"""
from __future__ import annotations

import json
import os
import re
import time

from ..tools import Workspace, tool_specs_anthropic, tool_specs_openai


# 시연 중 API가 느려져도 화면이 멈추지 않게: 한 번 호출당 기다리는 시간과 재시도 횟수를 제한한다.
# 넘기면 예외가 나고 Agent.ask가 오프라인 답변으로 넘어간다.
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "20"))
LLM_MAX_RETRIES = int(os.getenv("LLM_MAX_RETRIES", "1"))
LLM_TOTAL_TIMEOUT = float(os.getenv("LLM_TOTAL_TIMEOUT", "45"))  # 질문 하나(도구 호출 여러 번 포함)의 전체 한도


def _call_timeout(t0: float) -> float:
    """이번 호출에 줄 제한 시간. 남은 전체 시간을 재시도 횟수까지 나눠, 호출 중에도 전체 한도를 넘지 않게 한다."""
    left = LLM_TOTAL_TIMEOUT - (time.time() - t0)
    if left <= 1:
        raise TimeoutError(f"질문 하나에 {LLM_TOTAL_TIMEOUT:.0f}초를 넘겼어요")
    return min(LLM_TIMEOUT, left / (1 + LLM_MAX_RETRIES))


def _dump(r) -> str:
    return json.dumps(r, ensure_ascii=False, default=str)


class OpenAIProvider:
    name = "openai"

    def __init__(self, model: str | None = None, client=None, effort: str | None = None):
        if client is None:
            from openai import OpenAI
            client = OpenAI(timeout=LLM_TIMEOUT, max_retries=LLM_MAX_RETRIES)  # OPENAI_API_KEY 환경 변수를 읽는다
        self.client = client
        self.model = model or os.getenv("OPENAI_MODEL", "gpt-6.1-sol")
        self.effort = effort or os.getenv("OPENAI_REASONING_EFFORT") or None

    def run(self, system: str, history: list, question: str, ws: Workspace, max_steps: int = 8):
        items = [{"role": m["role"], "content": m["content"]} for m in history] + [{"role": "user", "content": question}]
        trace = []
        t0 = time.time()
        for _ in range(max_steps):
            kw = dict(model=self.model, instructions=system, input=items, tools=tool_specs_openai(), timeout=_call_timeout(t0))
            if self.effort:
                kw["reasoning"] = {"effort": self.effort}
            resp = self.client.responses.create(**kw)
            calls = [it for it in resp.output if getattr(it, "type", None) == "function_call"]
            if not calls:
                return resp.output_text, trace
            items += resp.output
            for c in calls:
                args = json.loads(c.arguments or "{}")
                result = ws.call(c.name, args)
                trace.append({"tool": c.name, "args": args, "result": result})
                items.append({"type": "function_call_output", "call_id": c.call_id, "output": _dump(result)})
        return "도구 호출 횟수 한도에 닿아 멈췄어요. 질문을 좁혀 다시 물어봐 주세요.", trace


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, model: str | None = None, client=None, max_tokens: int = 2000):
        if client is None:
            import anthropic
            client = anthropic.Anthropic(timeout=LLM_TIMEOUT, max_retries=LLM_MAX_RETRIES)  # ANTHROPIC_API_KEY 환경 변수를 읽는다
        self.client = client
        self.model = model or os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5")
        self.max_tokens = max_tokens

    def run(self, system: str, history: list, question: str, ws: Workspace, max_steps: int = 8):
        msgs = [{"role": m["role"], "content": m["content"]} for m in history] + [{"role": "user", "content": question}]
        trace = []
        t0 = time.time()
        for _ in range(max_steps):
            resp = self.client.messages.create(model=self.model, max_tokens=self.max_tokens, system=system, timeout=_call_timeout(t0),
                                               messages=msgs, tools=tool_specs_anthropic())
            uses = [b for b in resp.content if getattr(b, "type", None) == "tool_use"]
            if resp.stop_reason != "tool_use" or not uses:
                return "".join(getattr(b, "text", "") for b in resp.content if getattr(b, "type", None) == "text"), trace
            msgs.append({"role": "assistant", "content": resp.content})
            results = []
            for b in uses:
                result = ws.call(b.name, dict(b.input or {}))
                trace.append({"tool": b.name, "args": dict(b.input or {}), "result": result})
                results.append({"type": "tool_result", "tool_use_id": b.id, "content": _dump(result)})
            msgs.append({"role": "user", "content": results})
        return "도구 호출 횟수 한도에 닿아 멈췄어요. 질문을 좁혀 다시 물어봐 주세요.", trace


class OfflineProvider:
    """규칙 기반 답변기. 언어 모델이 없어도 핵심 질문(예측·근거·검증·경고·가정·메모)에 답한다."""
    name = "offline"
    model = "rules"

    def run(self, system: str, history: list, question: str, ws: Workspace, max_steps: int = 8):
        q = question
        units = sorted({str(u) for u in ws.fc[ws.keys[0]].unique()}, key=len, reverse=True)
        unit = next((u for u in units if u in q or u.replace("사", "") in q), None)
        named = [w for w in re.findall(r"([가-힣A-Za-z0-9_]+사)(?![가-힣])", q) if w not in ("회사",)]
        if unit is None and named and re.search(r"예측|실적|판매|왜|근거|설명|경고", q):  # 없는 대상은 지어내지 않고 알려 준다
            return (f"'{named[0]}'은(는) 예측표에 없어요. 예측 단위는 {', '.join(units[:12])} 중에서 골라 주세요.", [])
        family = next((f for f in ("컴파운드", "ABS", "PC") if f.lower() in q.lower()), None)
        months = sorted(ws.fc["대상월"].unique())
        month = None
        m = re.search(r"(20\d{2})[-./년 ]\s*(\d{1,2})", q)
        if m:
            month = f"{m.group(1)}-{int(m.group(2)):02d}"
        else:
            m = re.search(r"(\d{1,2})\s*월", q)
            if m:
                month = next((x for x in months if int(x[5:7]) == int(m.group(1))), None)
        trace = []

        def call(name, **args):
            r = ws.call(name, args)
            trace.append({"tool": name, "args": args, "result": r})
            return r

        pct = re.search(r"([+-]?\d+(?:\.\d+)?)\s*%", q)
        if re.search(r"만약|가정|시나리오|인상하면|인하하면|줄면|늘면|what", q) and family:
            if re.search(r"계획|생산", q):
                v = float(pct.group(1)) if pct else -10.0
                v = -abs(v) if re.search(r"줄|감소|하향", q) else v
                r = call("what_if", family=family, price_change_pct=None, price_apply_month=None, plan_change_pct=v,
                         plan_customer=unit, supply_ratio_pct=None, supply_month=None)
            else:
                v = float(pct.group(1)) if pct else 5.0
                v = -abs(v) if re.search(r"인하|내리", q) else v
                r = call("what_if", family=family, price_change_pct=v, price_apply_month=month, plan_change_pct=None,
                         plan_customer=None, supply_ratio_pct=None, supply_month=None)
            if "error" in r:
                return f"가정 계산에 실패했어요: {r['error']}", trace
            lines = [f"가정: {' / '.join(r['가정'])}", ""] + [
                f"- {x['대상월']}: 기준 {x['기준']:,.1f}톤 → 가정 {x['가정']:,.1f}톤 ({x['차이']:+,.1f}톤)" for x in r["대상월별 합계"]]
            return "\n".join(lines + ["", r["주의"]]), trace
        if re.search(r"권고|생산.*(조정|얼마)|구매|안전재고|발주", q):
            r = call("recommend_plan", family=family, service_level_pct=None, lead_time_months=None, opening_stock_t=None)
            if "error" in r:
                return r["error"], trace
            lines = ["생산 권고(현행 계획 = 영업 FCST 기준 대비):", ""] + [
                f"- {x['제품군']} {x['대상월']}: 수요 P50 {x['수요P50']:,.1f}톤(현행 {x['현행수요']:,.1f}톤, {x['수요편차(%)']:+.1f}%) → "
                f"권고 생산 {x['권고생산']:,.1f}톤, 조정 {x['생산조정(권고−현행)']:+,.1f}톤, 안전재고 {x['안전재고']:,.1f}톤"
                for x in r["권고"]]
            if r["알림"]:
                lines += ["", "편차 알림: " + ", ".join(f"{x['제품군']} {x['대상월']}({x['수요편차(%)']:+.1f}%)" for x in r["알림"])]
            return "\n".join(lines + ["", "가정: " + " / ".join(r["가정"][:3]), "승인 전에는 계획에 반영하지 않아요."]), trace
        if re.search(r"검증|정확|오차|WAPE|사다리|성능", q, re.I):
            r = call("get_validation", group_by=None)
            lad = r["사다리"]
            first, last = lad[0], lad[-1]
            lines = [f"과거 검증({len(r['원점'])}개 원점)에서 전년동월 방식의 오차(WAPE)는 {first['WAPE']}%, "
                     f"최종 예측은 {last['WAPE']}%예요.", ""] + [f"- {x['단계']}: WAPE {x['WAPE']}%, Bias {x['Bias']}%" for x in lad]
            return "\n".join(lines), trace
        if re.search(r"경고|확인할|주의|알림|이상", q):
            r = call("list_alerts", limit=5)
            lines = [f"확인이 필요한 예측은 {r['건수']}건이에요. 물량이 큰 순서로 5건:", ""] + [
                f"- {x[ws.keys[0]]} {x['제품군']} {x['대상월']}: {x['예측']:,.1f}톤 — {x['확인 이유']}" for x in r["목록"]]
            return "\n".join(lines), trace
        if re.search(r"메모|영업 ?의견|동향", q):
            kw = next((w for w in ("인상", "선발주", "재고", "프로젝트", "단종", "전환") if w in q), None)
            r = call("search_memos", keyword=kw, customer=None, limit=5)
            lines = [f"관련 메모 {r['건수']}건 중 최근 5건:", ""] + [f"- {x['작성일']} {x.get('거래처코드') or ''}: {x['내용']}" for x in r["메모"]]
            return "\n".join(lines + ["", r["주의"]]), trace
        if re.search(r"왜|근거|설명|이유|어떻게", q) and unit and family and month:
            r = call("explain_forecast", unit=unit, family=family, target_month=month)
            if "error" in r:
                return r["error"], trace
            lines = [f"{r['대상']} 예측은 {r['P50']:,.1f}톤(P10 {r['P10']:,.1f} ~ P90 {r['P90']:,.1f})이에요."]
            if r["사건"]:
                lines.append(f"이 달에 걸린 사건: {r['사건']}.")
            lines += ["", "신호별 기여:"] + [f"- {x['단계']}: {x['값']:,.1f}톤" + (f" ({x['기여']:+,.1f})" if x["기여"] is not None else "")
                                         for x in r["사다리"]]
            return "\n".join(lines), trace
        if re.search(r"실적|판매량|팔았", q):
            r = call("get_sales", unit=unit, family=family, start_month=None, end_month=None)
            lines = [f"{r['조건']['기간']} 판매 실적 합계는 {r['합계']:,.1f}톤이에요."] + [f"- {x['월']}: {x['톤']:,.1f}톤" for x in r["월별"][-6:]]
            return "\n".join(lines), trace
        r = call("get_forecast", unit=unit, family=family, target_month=month)
        if not r["행수"]:
            return "조건에 맞는 예측이 없어요. 예측 단위·제품군·대상월 이름을 확인해 주세요.", trace
        lines = [f"원점 {r['원점']} 기준 예측 {r['행수']}건, P50 합계 {r['합계_P50']:,.1f}톤이에요."] + [
            f"- {x[ws.keys[0]]} {x['제품군']} {x['대상월']}: {x['P50']:,.1f}톤 (P10 {x['P10']:,.1f} ~ P90 {x['P90']:,.1f})"
            + (f" — {x['사건']}" if x.get("사건") else "") for x in r["예측"][:8]]
        if r["행수"] > 8:
            lines.append(f"(전체 {r['행수']}건 중 8건만 표시)")
        return "\n".join(lines), trace


class AutoProvider:
    """키가 있는 실제 모델을 차례로 시도한다(LLM_PROVIDER가 있으면 그쪽 먼저). 모두 실패하면 예외 → Agent가 오프라인으로.
    예: OpenAI 크레딧 소진(429)이면 Anthropic으로 넘어간다."""

    def __init__(self, order: list[str]):
        self.order, self.name, self.model, self.note = order, order[0], "", ""

    def run(self, system, history, question, ws, max_steps=8):
        errs = []
        for n in self.order:
            try:
                p = OpenAIProvider() if n == "openai" else AnthropicProvider()
                out = p.run(system, history, question, ws, max_steps)
                self.name, self.model = p.name, p.model
                self.note = f"{' / '.join(errs)} → {n}로 답변" if errs else ""
                return out
            except Exception as e:  # 다음 제공자로
                errs.append(f"{n} 실패({type(e).__name__}: {str(e)[:80]})")
        raise RuntimeError("; ".join(errs))


def make_provider(name: str = "auto", model: str | None = None):
    """'auto'는 키가 있는 실제 모델을 LLM_PROVIDER → OpenAI → Anthropic 순으로 시도하고, 모두 실패하면 오프라인."""
    name = (name or "auto").lower()
    if name == "auto":
        keyed = [n for n, k in (("openai", "OPENAI_API_KEY"), ("anthropic", "ANTHROPIC_API_KEY")) if os.getenv(k)]
        pref = (os.getenv("LLM_PROVIDER") or "").lower()
        if pref in keyed:
            keyed.remove(pref)
            keyed.insert(0, pref)
        if len(keyed) > 1 and not model:
            return AutoProvider(keyed)
        name = keyed[0] if keyed else "offline"
    if name == "openai":
        return OpenAIProvider(model)
    if name == "anthropic":
        return AnthropicProvider(model)
    return OfflineProvider()

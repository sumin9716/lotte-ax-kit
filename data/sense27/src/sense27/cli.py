"""명령줄. LLM과 UI가 없어도 같은 숫자를 낼 수 있는 비상 시연 수단이다.

  python -m sense27.cli signals [--as-of 2026-07]
  python -m sense27.cli series jp_imports --start 2026-01 --partner China
  python -m sense27.cli scenarios
  python -m sense27.cli forecast B_fast_from_april --lead 2 --set rebound_start=2027-07
  python -m sense27.cli judge --lead 2
  python -m sense27.cli evidence "재고" --stance counter
  python -m sense27.cli tool observed_signals '{"as_of": "2026-07"}'
"""
from __future__ import annotations

import argparse
import json
import sys

from . import tools


def _changes(sets: list[str], mults: list[str]) -> list[dict]:
    out = []
    for op, items in (("set", sets), ("mult", mults)):
        for item in items or []:
            name, _, val = item.partition("=")
            try:
                val = float(val)
            except ValueError:
                pass  # 달(YYYY-MM)은 문자열 그대로
            out.append({"param": name, "op": op, "value": val})
    return out


def _show(result: dict) -> int:
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if "error" in result else 0


def _signals(result: dict) -> int:
    if "error" in result:
        return _show(result)
    p, s, inv, imp, x = (result[k] for k in ("production", "sales", "inventory", "imports", "excess"))
    print(f"기준 시점: {result['as_of']}")
    print(f"일본 내 생산  최근 3개월 지수 {p['index']} (평년 범위 {p['normal_range_index'][0]}~{p['normal_range_index'][1]}) → {p['reading']}, 전년비 {p['yoy_pct']:+}%")
    print(f"제조사 판매   최근 3개월 지수 {s['index']} (평년 범위 {s['normal_range_index'][0]}~{s['normal_range_index'][1]}) → {s['reading']}, 전년비 {s['yoy_pct']:+}%")
    print(f"제조사 재고   판매 대비 {inv['cover_months']}개월분 (같은 달 2023~2025: {inv['same_month_2023_2025']}) → {inv.get('reading', '비교 불가')}")
    yoy = f"{imp['yoy_pct']:+}%" if "yoy_pct" in imp else "자료 없음"
    print(f"완제품 수입   최근 3개월 전년비 {yoy}, 중국산 비중 {imp['china_share_pct']}%")
    if x.get("window"):
        print(f"누적 초과     {x['window'][0]}~{x['window'][1]}: 판매 {x['sales_units']:,}대, 일본 내 생산 {x['production_units']:,}대 "
              f"(일본 내 생산 몫 {x['domestic_share']}, 최근 2개월 {x['domestic_share_last2']})")
    for row in result.get("shipments_latest", []):
        print(f"공업회 출하   {row['period']}: {row['units_thousand']:,.0f}천 대, 전년비 {row['yoy_ratio_pct']}%")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="sense27", description="SENSE-27 명령줄")
    sub = ap.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("chat", help="오프라인 Agent에 같은 대화의 질문을 차례로 전달")
    a.add_argument("questions", nargs="+", metavar="질문")

    a = sub.add_parser("signals", help="최근 관측 신호 요약")
    a.add_argument("--as-of")
    a.add_argument("--json", action="store_true")

    a = sub.add_parser("series", help="통계 조회")
    a.add_argument("name")
    a.add_argument("--start")
    a.add_argument("--end")
    a.add_argument("--partner")

    sub.add_parser("scenarios", help="시나리오와 가정 목록")

    a = sub.add_parser("forecast", help="① 시나리오 전망")
    a.add_argument("scenario_id")
    a.add_argument("--lead", type=int)
    a.add_argument("--kg", type=float)
    a.add_argument("--set", action="append", default=[], metavar="가정=값")
    a.add_argument("--mult", action="append", default=[], metavar="가정=배수")

    a = sub.add_parser("judge", help="② 현재 판정")
    a.add_argument("--lead", type=int)
    a.add_argument("--as-of")

    a = sub.add_parser("evidence", help="근거 검색")
    a.add_argument("query", nargs="?", default="")
    a.add_argument("--stance")
    a.add_argument("--kind")
    a.add_argument("--limit", type=int, default=8)

    a = sub.add_parser("tool", help="도구를 이름과 JSON 인자로 직접 호출")
    a.add_argument("name")
    a.add_argument("args", nargs="?", default="{}")

    ns = ap.parse_args(argv)
    if ns.cmd == "chat":
        from .agent_app import Conversation

        chat = Conversation()
        for question in ns.questions:
            reply = chat.ask(question)
            print(f"\n질문  {question}\n\n{reply['answer']}")
        return 0
    if ns.cmd == "signals":
        result = tools.dispatch("observed_signals", {"as_of": ns.as_of})
        return _show(result) if ns.json else _signals(result)
    if ns.cmd == "series":
        result = tools.dispatch("lookup_series", {"series_name": ns.name, "start": ns.start, "end": ns.end, "partner": ns.partner})
        if "error" in result:
            return _show(result)
        print(f"{result['label']} ({result['unit']}) — {result['caution']}")
        for row in result["rows"]:
            yoy = "" if row["yoy_pct"] is None else f"  전년 동월 대비 {row['yoy_pct']:+}%"
            print(f"  {row['month']}  {row['value']:>12,.0f}{yoy}")
        print("출처:", "; ".join(result["citations"]))
        return 0
    if ns.cmd == "scenarios":
        result = tools.dispatch("list_scenarios")
        for s in result["scenarios"]:
            print(f"{s['id']:<20} {s['label']} — {s['params']}")
        print()
        for p in result["parameters"]:
            mark = "미검증 가정" if p["verified"] is False else p["kind"]
            print(f"{p['param']:<24} 기본 {p['default']!s:<8} 범위 {p['range']}  [{mark}] {p['label']}")
        return 0
    if ns.cmd == "forecast":
        return _show(tools.dispatch("run_forecast", {"scenario_id": ns.scenario_id, "changes": _changes(ns.set, ns.mult) or None,
                                                     "lead_months": ns.lead, "kg_per_unit": ns.kg}))
    if ns.cmd == "judge":
        return _show(tools.dispatch("judge_now", {"lead_months": ns.lead, "as_of": ns.as_of}))
    if ns.cmd == "evidence":
        result = tools.dispatch("search_evidence", {"query": ns.query, "stance": ns.stance, "kind": ns.kind, "limit": ns.limit})
        for card, cite in zip(result.get("cards", []), result.get("citations", [])):
            print(f"- ({card['stance']}/{card['kind']}) {card['claim_ko']}\n    {cite}")
        return 0
    return _show(tools.dispatch(ns.name, ns.args))


if __name__ == "__main__":
    sys.exit(main())

"""Agent가 부르는 도구 계층.

- 모든 도구는 JSON으로 직렬화되는 dict를 돌려준다. 실패하면 {"error": "..."} 를 돌려준다(예외를 던지지 않는다).
- TOOL_SPECS는 함수 호출(function calling)용 JSON Schema다. LLM SDK에 그대로 등록하고 dispatch()로 실행한다.
- LLM은 여기서 받은 숫자만 인용한다. 계산은 series / baseline / signals / forecast / judge가 한다.
- 조회 도구(lookup_series, observed_signals, list_scenarios, 근거·캘린더)는 지금 동작한다.
  전망·판정 도구는 forecast.py, judge.py가 구현되기 전까지 {"error": ..., "not_implemented": true}를 돌려준다.
"""
from __future__ import annotations

import json
from pathlib import Path

import yaml

from . import evidence, forecast, judge, scenarios, series, signals

CALENDAR_PATH = Path(__file__).resolve().parents[2] / "data" / "calendar" / "events_2027.yaml"


def lookup_series(series_name: str, start: str | None = None, end: str | None = None, partner: str | None = None) -> dict:
    out = series.lookup(series_name, start, end, partner)
    if out["source"]:
        out["citations"] = [evidence.cite(c) for c in evidence.get_evidence([out["source"]]) if "error" not in c]
    else:
        out["citations"] = []
        for source in out["series_sources"]:
            release = source["expected_release_month"]
            timing = f"공표 예상월 {release}" if release else "공표 시차 미확인"
            out["citations"].append(f"{source['publisher']} · {source['dataset']} ({source['unit']}) · "
                                    f"실적 귀속월 {source['through']}까지 · {timing} — {source['url']}")
    return out


def observed_signals(as_of: str | None = None) -> dict:
    return signals.observed(as_of)


def list_scenarios() -> dict:
    doc = scenarios.load()
    return {"question": doc["question"], "scenarios": scenarios.list_scenarios(doc),
            "parameters": [{"param": n, "label": s["label"], "meaning": s["meaning"], "default": s["default"], "range": s["range"],
                            "kind": s["kind"], "verified": s.get("verified"), "anchors": s.get("anchors") or [], "basis": s["basis"]}
                           for n, s in doc["parameters"].items()],
            "user_inputs": [{"name": n, **s} for n, s in doc["user_inputs"].items()],
            "counter_evidence": doc["counter_evidence"], "open_questions": doc["open_questions"]}


def run_forecast(scenario_id: str, changes: list[dict] | None = None, lead_months: int | None = None,
                 kg_per_unit: float | None = None) -> dict:
    scenarios.check_user_input("lead_months", lead_months)
    scenarios.check_user_input("kg_per_unit", kg_per_unit)
    return forecast.run(scenario_id, changes, lead_months, kg_per_unit)


def what_if(scenario_id: str, changes: list[dict], lead_months: int | None = None) -> dict:
    scenarios.check_user_input("lead_months", lead_months)
    return forecast.what_if(scenario_id, changes, lead_months)


def compare_scenarios(lead_months: int | None = None) -> dict:
    scenarios.check_user_input("lead_months", lead_months)
    return forecast.compare(lead_months)


def judge_now(lead_months: int | None = None, as_of: str | None = None, changes: list[dict] | None = None) -> dict:
    scenarios.check_user_input("lead_months", lead_months)
    return judge.now(lead_months, as_of, changes)


def judge_replay(start: str, end: str, lead_months: int) -> dict:
    scenarios.check_user_input("lead_months", lead_months)
    return judge.replay(start, end, lead_months)


def search_evidence(query: str = "", stance: str | None = None, kind: str | None = None, limit: int = 8) -> dict:
    hits = evidence.search_evidence(query, None, stance or None, kind or None, limit)
    return {"count": len(hits), "cards": hits, "citations": [evidence.cite(c) for c in hits]}


def get_evidence(ids: list[str]) -> dict:
    cards = evidence.get_evidence(ids)
    return {"cards": cards, "citations": [evidence.cite(c) for c in cards if "error" not in c]}


def calendar_events(month: int | None = None, type: str | None = None) -> dict:
    cal = yaml.safe_load(CALENDAR_PATH.read_text(encoding="utf-8"))
    events = cal["events"]
    if month:
        m = int(month)
        events = [e for e in events if int(e["start"][5:7]) <= m <= int(e["end"][5:7])]
    if type:
        events = [e for e in events if type in e["type"]]
    return {"year": cal["year"], "events": events,
            "note": "verified가 false인 일정은 미검증이다. 답변에 쓸 때 그 사실을 밝힌다."}


_FUNCS = {f.__name__: f for f in (lookup_series, observed_signals, list_scenarios, run_forecast, what_if, compare_scenarios,
                                   judge_now, judge_replay, search_evidence, get_evidence, calendar_events)}

_MONTH = {"type": "string", "pattern": "^[0-9]{4}-[0-9]{2}$"}
_LEAD = {"type": "integer", "minimum": 0, "maximum": 3,
         "description": "소재 발주시차(개월). 사용자가 직접 말한 값만 넣는다. 말하지 않았으면 넣지 않는다."}
_CHANGES = {
    "type": "array",
    "description": "조건 변경 목록. 가정 이름은 list_scenarios의 parameters에서 확인한다.",
    "items": {"type": "object", "additionalProperties": False, "required": ["param", "op", "value"],
              "properties": {"param": {"type": "string"},
                             "op": {"type": "string", "enum": ["set", "mult"], "description": "set=값 지정, mult=현재 값에 배수"},
                             "value": {"type": ["number", "string"], "description": "숫자, 또는 달(YYYY-MM)"}}},
}


def _spec(name: str, description: str, properties: dict | None = None, required: list[str] | None = None) -> dict:
    return {"name": name, "description": description,
            "parameters": {"type": "object", "additionalProperties": False,
                           "properties": properties or {}, "required": required or []}}


TOOL_SPECS: list[dict] = [
    _spec("lookup_series", "수집해 둔 공개 통계의 월별 값과 전년 동월 대비를 조회한다. 값마다 출처 표기가 따라온다.",
          {"series_name": {"type": "string", "enum": list(series.CATALOG)}, "start": _MONTH, "end": _MONTH,
           "partner": {"type": "string", "description": "jp_imports의 원산지(World, China, Thailand…), kr_abs_exports의 상대국(Japan, China…)"}},
          ["series_name"]),
    _spec("observed_signals", "최근 3개월의 일본 내 생산·제조사 판매·완제품 수입·제조사 재고가 평년에 비해 어디에 있는지 요약한다. "
          "as_of를 주면 그 달까지의 자료만 쓴다.", {"as_of": _MONTH}),
    _spec("list_scenarios", "핵심 질문, 시나리오 목록, 가정(값·범위·근거 기준점·검증 여부), 반대 근거, 미해결 질문을 돌려준다."),
    _spec("run_forecast", "시나리오 하나의 2027년 일본 내 월별 생산과 지수를 계산한다. lead_months를 주면 ABS 수요지수도 나온다. "
          "숫자는 반드시 이 결과에서만 인용한다.",
          {"scenario_id": {"type": "string"}, "changes": _CHANGES, "lead_months": _LEAD,
           "kg_per_unit": {"type": "number", "exclusiveMinimum": 0,
                           "description": "대당 ABS 사용량(kg). 사용자가 직접 말한 값만 넣는다."}},
          ["scenario_id"]),
    _spec("what_if", "가정을 바꿨을 때 전후 월별 생산과 차이를 돌려준다. '만약 ~라면' 질문에 쓴다.",
          {"scenario_id": {"type": "string"}, "changes": _CHANGES, "lead_months": _LEAD}, ["scenario_id", "changes"]),
    _spec("compare_scenarios", "시나리오 전부의 월별 지수를 한 표로 돌려준다. 달마다 시나리오 간 벌어진 폭도 함께 준다.",
          {"lead_months": _LEAD}),
    _spec("judge_now", "최근 실적이 어느 시나리오와 양립하는지, 아직 구분되지 않는 시나리오와 구분되는 시점, "
          "발주시차를 반영한 현재 판정(앞당김·유지·축소)을 돌려준다.",
          {"lead_months": _LEAD, "as_of": _MONTH, "changes": _CHANGES}),
    _spec("judge_replay", "과거 시점부터 한 달씩 옮겨 가며 판정이 언제 바뀌었는지 보여 준다.",
          {"start": _MONTH, "end": _MONTH, "lead_months": _LEAD}, ["start", "end", "lead_months"]),
    _spec("search_evidence", "근거 카드를 검색한다. stance=counter로 반대 근거만, kind로 사실/추정만 걸러 볼 수 있다.",
          {"query": {"type": "string"}, "stance": {"type": "string", "enum": ["support", "counter", "context"]},
           "kind": {"type": "string", "enum": ["FACT", "ESTIMATE", "ASSUMPTION"]},
           "limit": {"type": "integer", "minimum": 1, "maximum": 30}}),
    _spec("get_evidence", "근거 id 목록으로 카드 원문과 출처 표기를 가져온다.",
          {"ids": {"type": "array", "items": {"type": "string"}}}, ["ids"]),
    _spec("calendar_events", "2027년 캘린더 요인(규제, 휴일, 성수기)을 월·분류로 조회한다.",
          {"month": {"type": "integer", "minimum": 1, "maximum": 12}, "type": {"type": "string"}}),
]


def dispatch(name: str, arguments: dict | str | None = None) -> dict:
    """도구 이름과 인자(JSON 문자열 또는 dict)를 받아 실행한다. 오류는 {"error": ...}로 돌려준다."""
    if name not in _FUNCS:
        return {"error": f"알 수 없는 도구 '{name}'. 사용 가능: {', '.join(_FUNCS)}"}
    try:
        args = json.loads(arguments) if isinstance(arguments, str) and arguments.strip() else arguments
        if args is None or args == "":
            args = {}
        if not isinstance(args, dict):
            raise ValueError("도구 인자는 JSON 객체로 입력해 주세요.")
        args = {k: v for k, v in args.items() if v is not None}
        return _FUNCS[name](**args)
    except NotImplementedError as e:
        return {"error": str(e), "not_implemented": True}
    except (ValueError, TypeError, KeyError, OverflowError) as e:
        return {"error": f"{type(e).__name__}: {e}"}

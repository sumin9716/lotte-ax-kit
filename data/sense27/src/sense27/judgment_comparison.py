"""같은 대화에서 저장된 발주 판정을 실적 기준월과 시나리오별로 비교한다."""
from __future__ import annotations

from . import series
from .agent_views import _assumption_value


def _completed_judgment(turn):
    for call in turn.get("reply", {}).get("trace", []):
        # 조건 변경에는 판정에 앞서 허용 가정을 조회하는 단계가 있다.
        if call.get("tool") == "list_scenarios":
            continue
        result = call.get("result", {})
        if (call.get("tool") == "judge_now" and result.get("decision", {}).get("now")
                and not result.get("needs") and result.get("scenarios")):
            return call
        # 근거 조회 등 다른 답변을 보강하려고 호출한 후속 판정은 비교 기준에서 제외한다.
        break
    return None


def _specified_assumptions(call):
    """판정 도구가 받은 가정만 표시한다. 시나리오의 미지정 기본값을 추측하지 않는다."""
    values = {}
    for change in call.get("args", {}).get("changes") or []:
        param, value = change["param"], change["value"]
        if param == "band_pct":
            continue  # 각 시나리오에 실제 적용한 값이 결과에 들어 있다.
        text = f"{value:g}배" if change.get("op") == "mult" else _assumption_value(param, value)
        values.setdefault(param, []).append(text)
    return {param: " → ".join(steps) for param, steps in values.items()}


def _production_window(order_month, lead):
    start = series.shift(series.parse_ym(order_month), lead)
    return f"{series.ym(start)} ~ {series.ym(series.shift(start, 2))}"


def judgment_comparison(turns, number):
    """선택한 턴과 직전 완료 판정의 같은 실적·발주월·시나리오를 대조한다. 턴 번호는 0부터 센다."""
    if not 0 < number < len(turns):
        return None
    current = _completed_judgment(turns[number])
    if current is None:
        return None
    for previous_number in range(number - 1, -1, -1):
        previous = _completed_judgment(turns[previous_number])
        if previous is not None:
            break
    else:
        return None
    old, new = previous["result"], current["result"]
    as_of, order_month = new.get("as_of") or {}, new.get("order_month")
    if (not as_of.get("production") or not order_month
            or old.get("as_of") != as_of or old.get("order_month") != order_month):
        return None
    old_paths = {s.get("id"): s for s in old["scenarios"]}
    paths = new["scenarios"]
    if (None in old_paths or len(old_paths) != len(old["scenarios"]) or len(old_paths) != len(paths)
            or set(old_paths) != {s.get("id") for s in paths}):
        return None

    rows = []

    def add(label, before, after):
        rows.append({"항목": label, "직전 판정": before, "이번 판정": after})

    add("ABS 공급 준비", old["decision"]["now"], new["decision"]["now"])
    old_lead, new_lead = old.get("lead_months"), new.get("lead_months")
    if old_lead is not None and new_lead is not None:
        add("발주시차", f"{old_lead}개월", f"{new_lead}개월")
        if old_lead != new_lead:
            add("대상 생산 기간", _production_window(order_month, old_lead), _production_window(order_month, new_lead))
    before_inputs, after_inputs = _specified_assumptions(previous), _specified_assumptions(current)
    labels = {a["param"]: a["label"] for a in new.get("axes", [])}
    for param in dict.fromkeys([*before_inputs, *after_inputs]):
        if before_inputs.get(param) != after_inputs.get(param):
            add(labels.get(param, param), before_inputs.get(param, "추가 지정 없음"), after_inputs.get(param, "추가 지정 없음"))

    for field, label, fmt in (("band_pct", "판정 폭", "{:g}%"), ("window_index", "3개월 평균 생산지수", "{:.1f}"),
                              ("advance_threshold", "앞당김 기준선", "{:g}"), ("reduce_threshold", "축소 기준선", "{:g}"),
                              ("action_now", "시나리오별 판정", "{}")):
        pairs = [(old_paths[s["id"]].get(field), s.get(field)) for s in paths]
        if len(set(pairs)) == 1:
            before, after = pairs[0]
            if field != "action_now" and before is not None and after is not None:
                add(label, fmt.format(before), fmt.format(after))
        else:
            for path, (before, after) in zip(paths, pairs):
                if before is not None and after is not None:
                    add(f"{label} · {path['label']}", fmt.format(before), fmt.format(after))
    if all(row["직전 판정"] == row["이번 판정"] for row in rows):
        return None
    return {"previous_number": previous_number, "as_of": as_of["production"], "order_month": order_month,
            "scope": f"{len(paths)}개 시나리오", "rows": rows}

"""관측 당시의 생산·판매 신호로 시나리오를 비교하고 발주 시점을 판정한다."""
from __future__ import annotations

from itertools import combinations
from math import dist

from . import forecast, scenarios, series, signals


ACTIONS = ("앞당김", "유지", "축소")
OBSERVED_AXES = {
    "remaining_excess_rate": "sales_excess_rate_last3",
    "domestic_share_up": "domestic_share",
}
REBOUND_AXES = ("payback_ratio", "rebound_start", "payback_months", "domestic_share_down")


def _later(month: str, lag: int) -> str:
    return series.ym(series.shift(series.parse_ym(month), lag))


def _action(index: float, advance_threshold: float, reduce_threshold: float) -> str:
    if index >= advance_threshold:
        return ACTIONS[0]
    if index <= reduce_threshold:
        return ACTIONS[2]
    return ACTIONS[1]


def _order_windows(path: dict | None, order_month: str, lead_months: int | None, band_pct: float) -> dict:
    """발주 달에 시차를 더한 달부터 연속된 세 달이 있는 경우만 평균을 낸다."""
    advance_threshold = 100 + band_pct
    reduce_threshold = 100 - band_pct
    months = path["months"] if path is not None else []
    result = {"band_pct": band_pct, "advance_threshold": advance_threshold, "reduce_threshold": reduce_threshold,
              "action_now": None, "window_index": None, "reduce_order_from": None,
              "path_end": months[-1] if months else None, "reduce_checked_until": None,
              "window_start": None, "window_end": None}
    if path is None or lead_months is None:
        return result
    for i, production_month in enumerate(months[:-2]):
        order = _later(production_month, -lead_months)
        if order < order_month:
            continue
        mean = sum(path["index"][i:i + 3]) / 3
        action = _action(mean, advance_threshold, reduce_threshold)
        result["reduce_checked_until"] = order
        if order == order_month:
            result.update(action_now=action, window_index=mean,
                          window_start=production_month, window_end=months[i + 2])
        if action == ACTIONS[2] and result["reduce_order_from"] is None:
            result["reduce_order_from"] = order
    return result


def _pairs(paths: dict, ids: list[str], publication_lag: int) -> list[dict]:
    pairs = []
    for first, second in combinations(ids, 2):
        first_diff = None
        if first in paths and second in paths:
            a, b = paths[first], paths[second]
            band = a["params"]["band_pct"]
            first_diff = next((month for month, x, y in zip(a["months"], a["index"], b["index"])
                               if abs(x - y) > band), None)
        pairs.append({"pair": [first, second], "first_diff_month": first_diff,
                      "data_available": _later(first_diff, publication_lag) if first_diff else None})
    return pairs


def now(lead_months: int | None = None, as_of: str | None = None, changes: list[dict] | None = None) -> dict:
    """현재(또는 as_of 시점) 판정.

    인자
      lead_months  소재 발주시차(개월, 0~3). 사용자가 준 값만
      as_of        "YYYY-MM". 그 달까지의 실적만 쓴다(과거 시점 재생). None이면 최신
      changes      모든 시나리오에 공통으로 적용할 조건 변경(예: 판정 폭, 일본 내 생산 몫)

    반환
      as_of              signals.observed()의 as_of 그대로
      order_month        판정 대상 발주 달 = 최신 실적 달 + 공표 시차 (지금 실제로 발주하는 달)
      observed           signals.observed(as_of) 결과 전체
      axes               가정 축별 판별 상태 [{"param", "label", "status": "관측으로 좁혀짐"|"구분 불가",
                           "observed_hint": 관측에서 읽히는 값 또는 None, "distinguishable_from": 실적이 나오는 달 또는 None}]
      scenarios          [{"id", "label", "compatible": 허용 범위로 자른 관측값과 충돌하지 않는가,
                           "distance": 관측 가능한 비율 축의 유클리드 거리(관측이 없으면 None),
                           "band_pct": 발주시차와 무관하게 이 시나리오에 적용한 판정 폭(%),
                           "advance_threshold": '앞당김' 기준 지수(100 + band_pct 이상),
                           "reduce_threshold": '축소' 기준 지수(100 - band_pct 이하),
                           "action_now": ACTIONS 중 하나 또는 None, "window_index": 판정에 쓴 3개월 평균 ABS 지수 또는 None,
                           "reduce_order_from": '축소'가 처음 나오는 발주 달 또는 None,
                           "path_end": 생산 경로의 마지막 달(YYYY-MM). 경로가 없으면 None,
                           "reduce_checked_until": 연속 세 달의 생산지수로 축소 여부를 검사한 마지막 발주 달(YYYY-MM).
                              발주시차가 없거나 검사할 구간이 없으면 None,
                           "window_start", "window_end": window_index를 계산한 세 생산월의 첫 달과 마지막 달(YYYY-MM).
                              발주시차가 없거나 해당 구간을 계산할 수 없으면 둘 다 None}]
      indistinguishable  지금 실적으로 서로 구분되지 않는 시나리오 id 묶음의 리스트 [[id, id, ...], ...]
      distinguishable_from  [{"pair": [id, id], "first_diff_month": 두 경로가 판정 폭 넘게 벌어지는 첫 달,
                              "data_available": 그 달 생산 실적이 공표되는 달}]
      lead_months        입력값 그대로
      needs              빠진 입력 목록. lead_months가 None이면 ["lead_months"]
      decision           {"now": ACTIONS 중 하나 | "갈림" | None, "basis": 한 문장,
                          "agreed_by": 같은 판정을 낸 시나리오 id}
      evidence, notes
    """
    if lead_months is not None and type(lead_months) is not int:
        raise ValueError("발주시차는 정수 개월로 입력해 주세요.")
    doc = scenarios.load()
    scenarios.check_user_input("lead_months", lead_months, doc)
    observed = signals.observed(as_of)
    lag = observed["publication_lag_months"]["production"]
    order_month = _later(observed["as_of"]["production"], lag)
    first_rebound_release = _later(doc["window"]["prebuy_end"], 1 + lag)

    supplied = [] if changes is None else changes
    if not isinstance(supplied, list) or any(not isinstance(c, dict) for c in supplied):
        raise ValueError("가정 변경은 param, op, value를 담은 목록으로 입력해 주세요.")
    given = {c.get("param") for c in supplied if c.get("op", "set") == "set"}
    obs_changes, axes, missing, comparison = [], [], [], {}
    for param, field in OBSERVED_AXES.items():
        hint = observed["excess"].get(field)
        if hint is not None:
            low, high = doc["parameters"][param]["range"]
            value = max(low, min(high, hint))
            obs_changes.append({"param": param, "op": "set", "value": value})
            comparison[param] = value
        elif param not in given:
            missing.append(param)
        axes.append({"param": param, "label": doc["parameters"][param]["label"],
                     "status": "관측으로 좁혀짐" if hint is not None else "구분 불가",
                     "observed_hint": hint, "distinguishable_from": None})
    for param in REBOUND_AXES:
        axes.append({"param": param, "label": doc["parameters"][param]["label"],
                     "status": "구분 불가", "observed_hint": None,
                     "distinguishable_from": first_rebound_release})

    paths, groups, rows = {}, {}, []
    changed_assumptions = set()
    changes_at_origin = obs_changes + supplied
    for scenario in doc["scenarios"]:
        sid = scenario["id"]
        if missing:
            params = scenarios.effective_params(sid, changes_at_origin, doc)
            path = None
        else:
            path = forecast.path(sid, changes_at_origin, as_of=as_of)
            paths[sid] = path
            params = path["params"]
        window = _order_windows(path, order_month, lead_months, params["band_pct"])
        if supplied:
            original = scenarios.effective_params(sid, obs_changes, doc)
            for change in supplied:
                name = change["param"]
                if params[name] != original[name] or (name in OBSERVED_AXES and name not in comparison):
                    changed_assumptions.add(name)
        coordinate = tuple(params[param] for param in comparison)
        groups.setdefault(coordinate, []).append(sid)
        distance = dist(coordinate, tuple(comparison.values())) if comparison else None
        rows.append({"id": sid, "label": scenario["label"], "compatible": distance in (None, 0.0),
                     "distance": distance, **window})

    ids = [r["id"] for r in rows]
    actions = {r["action_now"] for r in rows}
    needs = (["lead_months"] if lead_months is None else []) + missing
    decision = {"now": None, "agreed_by": []}
    if needs:
        decision["basis"] = "판정에 필요한 입력을 확인해 주세요. " + ", ".join(needs)
    elif None in actions:
        decision["basis"] = "판정 구간에 필요한 세 달의 생산 전망을 모두 확보할 수 없어요."
    elif len(actions) == 1:
        decision.update(now=rows[0]["action_now"], agreed_by=ids,
                        basis="모든 시나리오에서 발주시차를 적용한 세 달의 평균 생산지수가 같은 판정을 가리켜요.")
    else:
        decision.update(now="갈림", basis="시나리오별 세 달의 평균 생산지수가 서로 다른 공급 준비 판정을 가리켜요.")
    if changed_assumptions:
        labels = ", ".join(doc["parameters"][name]["label"] for name in doc["parameters"] if name in changed_assumptions)
        explanation = f"사용자 가정에 따른 조건부 분석이에요({labels}). "
        if any(not row["compatible"] for row in rows):
            explanation += "사용자가 적용한 값이 해당 실적월의 관측을 반영한 기준값과 달라요. "
        decision["basis"] = explanation + decision["basis"]
    return {"as_of": observed["as_of"], "order_month": order_month, "observed": observed,
            "axes": axes, "scenarios": rows, "indistinguishable": list(groups.values()),
            "distinguishable_from": _pairs(paths, ids, lag), "lead_months": lead_months,
            "needs": needs, "decision": decision, "evidence": list(observed["evidence"]),
            "notes": [*observed.get("notes", []),
                      "발주 판정은 일본 내 생산에 연동한 지수와 시나리오 가정에 따라 달라져요.",
                      "실적 기준월에 공표 시차를 더해 발주 판단 시점을 계산했어요."]}


def replay(start: str, end: str, lead_months: int) -> dict:
    """start~end의 달마다 as_of를 옮겨 가며 now()를 불러, 판정이 언제 바뀌었는지 보여 준다.

    반환
      steps    [{"as_of": 실적 귀속월, "order_month": 공표 시차를 반영한 발주월,
                 "production_index": 최근 3개월 지수, "reading": 평년 범위 판독,
                 "decision": now()의 decision["now"]}]
      changes  판정이 바뀐 달 [{"as_of", "from", "to"}]
    """
    first, last = series.parse_ym(start), series.parse_ym(end)
    if first > last:
        raise ValueError("재생 시작 달이 종료 달보다 늦어요.")
    if lead_months is None:
        raise ValueError("판정을 재생하려면 발주시차를 입력해 주세요.")
    steps, changed = [], []
    for month in series.month_range(first, last):
        cutoff = series.ym(month)
        j = now(lead_months=lead_months, as_of=cutoff)
        if j["as_of"]["production"] != cutoff:
            raise ValueError(f"{cutoff}에 해당하는 생산 실적이 없어요.")
        production = j["observed"]["production"]
        decision = j["decision"]["now"]
        if steps and decision != steps[-1]["decision"]:
            changed.append({"as_of": cutoff, "from": steps[-1]["decision"], "to": decision})
        steps.append({"as_of": cutoff, "order_month": j["order_month"], "production_index": production["index"],
                      "reading": production["reading"], "decision": decision})
    return {"steps": steps, "changes": changed}

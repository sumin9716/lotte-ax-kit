"""① 전망 엔진 — 시나리오별 2027년 일본 내 월별 생산과 ABS 수요지수.

계산식은 docs/03_아키텍처.md 3절, 합격 기준은 tests/contract/test_forecast_contract.py.
함수 이름·인자·반환 키는 판정(judge), 도구(tools), 평가(evals)가 함께 쓰는 인터페이스다.
바꿀 때는 docs/DECISIONS.md에 이유를 남기고 계약 테스트와 docs/03_아키텍처.md를 함께 고친다.

원칙
- 결정적이다. 같은 입력이면 같은 출력. 난수·현재 시각·네트워크를 쓰지 않는다.
- 숫자는 series / baseline / scenarios 모듈에서만 가져온다. 이 파일에 통계 값을 직접 적지 않는다.
- 가정으로 계산한 값에는 가정 목록을 붙여 내보낸다. 회사 내부 값(점유율·판매량)의 기본값을 두지 않는다.
"""
from __future__ import annotations

from . import baseline, evidence, scenarios, series


def _path(doc: dict, params: dict, as_of: str | None) -> dict:
    cut = series.parse_ym(as_of) if as_of is not None else None
    if cut is not None and series.ym(cut) != as_of:
        raise scenarios.ScenarioError("실적 기준월은 YYYY-MM 형식으로 입력해 주세요.")
    sales = series.meti("sales", as_of=cut)
    production = series.meti("production", as_of=cut)
    common_months = sales.keys() & production.keys()
    if not common_months:
        raise scenarios.ScenarioError("이 시점에 생산과 판매 실적이 함께 있는 달이 없어요.")
    last = max(common_months)
    years = tuple(doc["baseline"]["years"])
    if last < (max(years), 12):
        raise scenarios.ScenarioError("이 시점에는 평년 기준선에 필요한 실적이 모두 나와 있지 않아요.")
    base_p = baseline.monthly("production", years)
    base_s = baseline.monthly("sales", years)

    prebuy_start = series.parse_ym(doc["window"]["prebuy_start"])
    prebuy_end = series.parse_ym(doc["window"]["prebuy_end"])
    first_future = series.shift(last, 1)
    observed_months = series.month_range(prebuy_start, min(last, prebuy_end))
    future_months = series.month_range(max(first_future, prebuy_start), prebuy_end)
    # 관측 도구와 같은 단위로 누적 초과분을 한 번 반올림한다.
    observed = round(sum(sales[m] - base_s[m[1]] for m in observed_months))
    rate = params["remaining_excess_rate"]
    remaining = rate * sum(base_s[m[1]] for m in future_months)
    total_excess = observed + remaining
    prebuy = params["payback_ratio"] * total_excess

    duration = params["payback_months"]
    if not isinstance(duration, int) or isinstance(duration, bool):
        raise scenarios.ScenarioError("반납 기간은 정수 개월로 입력해 주세요.")
    rebound = series.parse_ym(params["rebound_start"])
    last_payback = series.shift(rebound, duration - 1)
    payback = series.month_range(rebound, last_payback) if prebuy else []
    payback_sales = sum(base_s[m[1]] for m in payback)

    compute_until = series.parse_ym(doc["target"]["compute_until"])
    months = series.month_range(first_future, compute_until)
    base_values = [base_p[m[1]] for m in months]
    estimates = []
    for month, normal in zip(months, base_values):
        sales_normal = base_s[month[1]]
        if prebuy_start <= month <= prebuy_end:
            change = params["domestic_share_up"] * rate * sales_normal
        elif payback and rebound <= month <= last_payback:
            change = -params["domestic_share_down"] * prebuy * sales_normal / payback_sales
        else:
            change = 0.0
        estimates.append(max(0.0, normal + change))

    return {
        "months": [series.ym(m) for m in months],
        "baseline": base_values,
        "production": estimates,
        "index": [p / b * 100 for p, b in zip(estimates, base_values)],
        "params": params,
        "as_of": series.ym(last),
        "derived": {
            "excess_observed": observed,
            "excess_remaining": remaining,
            "excess_total": total_excess,
            "prebuy_units": prebuy,
            "payback_window": [series.ym(rebound), series.ym(last_payback)] if payback else None,
        },
    }


def path(scenario_id: str, changes: list[dict] | None = None, as_of: str | None = None) -> dict:
    """시나리오의 월별 경로. 마지막 실적 다음 달부터 2028-03(target.compute_until)까지.

    as_of("YYYY-MM")를 주면 그 달까지의 실적만 쓴다(과거 시점 재생용). None이면 최신 실적까지.

    반환
      months      ["2026-10", ..., "2028-03"] (as_of가 없을 때)
      baseline    기준선 생산(대)
      production  시나리오 생산(대)
      index       production / baseline × 100
      params, derived   run()과 같은 뜻
    """
    doc = scenarios.load()
    params = scenarios.effective_params(scenario_id, changes, doc)
    full = _path(doc, params, as_of)
    return {key: full[key] for key in ("months", "baseline", "production", "index", "params", "derived")}


def run(scenario_id: str, changes: list[dict] | None = None, lead_months: int | None = None,
        kg_per_unit: float | None = None, as_of: str | None = None) -> dict:
    """시나리오 하나의 2027년 전망. path()에서 2027년 열두 달을 잘라 낸 것이다.

    인자
      scenario_id   data/scenarios/japan_rac_2027.yaml의 시나리오 id
      changes       조건 변경 목록 [{"param": 가정 이름, "op": "set"|"mult", "value": 값}] — scenarios.effective_params로 적용
      lead_months   소재 발주시차(개월, 0~3). 사용자가 준 값만. None이면 abs_index를 내지 않는다
      kg_per_unit   대당 ABS 사용량(kg). 사용자가 준 값만. None이면 abs_tonnes를 내지 않는다

    반환 (모든 리스트는 months와 같은 순서, 길이 12)
      scenario     {"id", "label", "params": 실제 계산에 쓴 가정 값}
      months       ["2027-01", ..., "2027-12"]
      baseline     기준선 생산(대) — baseline.monthly("production")
      production   시나리오 생산(대), 0 미만으로 내려가지 않는다
      index        production / baseline × 100
      abs_index    일본 생산 연동 ABS 수요지수 = lead_months개월 뒤 달의 index. lead_months가 None이면 None
      abs_tonnes   lead_months개월 뒤 달의 production × kg_per_unit ÷ 1000 (톤). 둘 중 하나라도 None이면 None
      as_of        계산에 쓴 마지막 실적 달
      lead_months  입력값 그대로
      year_total   {"baseline": 합계, "production": 합계, "index": 비율×100}
      derived      {"excess_observed": 관측된 시장 초과분(대), "excess_remaining": 남은 기간 가정분(대),
                    "excess_total": 합계, "prebuy_units": 선구매 규모 = payback_ratio × excess_total,
                    "payback_window": [시작 달, 끝 달] 또는 None(반동 없음)}
      band         {"pct": 판정 폭, "basis": 설명}
      assumptions  [{"param", "label", "value", "kind", "verified", "anchors"}] — 계산에 쓴 가정 전부
      evidence     계산에 쓴 통계의 근거 카드 id
      notes        읽는 사람이 알아야 할 한계(범위, 기준선 오차 등)
    """
    doc = scenarios.load()
    scenarios.check_user_input("lead_months", lead_months, doc)
    scenarios.check_user_input("kg_per_unit", kg_per_unit, doc)
    if lead_months is not None and (not isinstance(lead_months, int) or isinstance(lead_months, bool)):
        raise scenarios.ScenarioError("소재 발주시차는 정수 개월로 입력해 주세요.")
    if isinstance(kg_per_unit, bool):
        raise scenarios.ScenarioError("대당 ABS 사용량은 kg 단위의 숫자로 입력해 주세요.")

    params = scenarios.effective_params(scenario_id, changes, doc)
    full = _path(doc, params, as_of)
    first, last = doc["target"]["horizon"]
    try:
        start = full["months"].index(first)
        stop = full["months"].index(last) + 1
    except ValueError as exc:
        raise scenarios.ScenarioError("이 실적 기준월에서 전망 대상 전체 기간을 계산할 수 없어요.") from exc

    result = {key: full[key][start:stop] for key in ("months", "baseline", "production", "index")}
    result["abs_index"], result["abs_tonnes"] = None, None
    if lead_months is not None:
        if stop + lead_months > len(full["months"]):
            raise scenarios.ScenarioError("발주시차를 적용할 생산 전망 기간이 부족해요.")
        later = slice(start + lead_months, stop + lead_months)
        result["abs_index"] = full["index"][later]
        if kg_per_unit is not None:
            result["abs_tonnes"] = [p * float(kg_per_unit) / 1000 for p in full["production"][later]]

    label = next(s["label"] for s in doc["scenarios"] if s["id"] == scenario_id)
    production_sum = sum(result["production"])
    baseline_sum = sum(result["baseline"])
    assumptions = [
        {"param": name, "label": spec["label"], "value": params[name], "kind": spec["kind"],
         "verified": spec.get("verified"), "anchors": list(spec.get("anchors", []))}
        for name, spec in doc["parameters"].items()
    ]
    evidence_ids = list(dict.fromkeys([
        *doc["baseline"]["evidence"],
        series.CATALOG[doc["target"]["series"]][2],
        series.CATALOG[doc["target"]["market_series"]][2],
    ]))
    band_basis = doc["parameters"]["band_pct"]["basis"]
    notes = [
        f"생산 전망의 범위는 {series.CATALOG[doc['target']['series']][0]}예요.",
        "평년은 과거 동월 평균이고, 반동 시점과 반납 규모는 시나리오 가정에 따라 달라져요.",
        "ABS 지수와 환산 톤수는 일본 내 생산에 연동된 값이에요. 회사별 점유율과 판매량은 공개 통계로 알 수 없어요.",
    ]
    if as_of is not None:
        if as_of != full["as_of"]:
            notes.append(f"요청한 {as_of}까지의 자료 중 생산·판매가 함께 있는 마지막 실적월은 {full['as_of']}예요.")
        # 과거 경로에 현재 시나리오를 적용한다. 게시 시점이 불명확한 카드가 당시의 사실로 인용되지 않도록 한다.
        ids = set(evidence_ids)
        for item in assumptions:
            ids.update(item["anchors"])
        cards = evidence.get_evidence(sorted(ids))
        known = {c["id"] for c in cards if c.get("published") and c["published"][:7] <= full["as_of"]}
        evidence_ids = [i for i in evidence_ids if i in known]
        for item in assumptions:
            item["anchors"] = [i for i in item["anchors"] if i in known]
        band_basis = "사용자가 선택한 시나리오의 판정 폭을 적용했어요."
        source_card = series.CATALOG[doc["target"]["market_series"]][2]
        source_url = next((c.get("url") for c in cards if c["id"] == source_card), None)
        if source_url:
            notes.append(f"일본 경제산업성 생산동태통계의 월별 생산·판매를 {full['as_of']}까지 잘라 계산했어요. 통계표 {source_url}")
        notes.append("현재 보관된 통계로 과거를 재생해요. 이후 공표된 정정치는 포함될 수 있어요. "
                     "가정은 현재 설정이고, 근거 카드는 기준월까지 게시된 것을 확인한 경우에만 표시해요.")

    result.update(
        scenario={"id": scenario_id, "label": label, "params": params},
        as_of=full["as_of"], lead_months=lead_months,
        year_total={"baseline": baseline_sum, "production": production_sum,
                    "index": production_sum / baseline_sum * 100},
        derived=full["derived"], band={"pct": params["band_pct"], "basis": band_basis},
        assumptions=assumptions, evidence=evidence_ids, notes=notes,
    )
    return result


def what_if(scenario_id: str, changes: list[dict], lead_months: int | None = None) -> dict:
    """조건을 바꾸기 전과 후.

    반환
      before, after   run()의 결과 전체
      changed         [{"param", "before", "after"}]
      delta           {"production": 달별 차이(대) 12개, "index": 달별 차이(포인트) 12개,
                       "year_total_pct": 연간 생산 합계의 변화율(%)}
    """
    before = run(scenario_id, lead_months=lead_months)
    after = run(scenario_id, changes=changes, lead_months=lead_months)
    old, new = before["scenario"]["params"], after["scenario"]["params"]
    changed = [{"param": name, "before": old[name], "after": new[name]}
               for name in dict.fromkeys(change["param"] for change in changes) if old[name] != new[name]]
    delta = {key: [a - b for a, b in zip(after[key], before[key])] for key in ("production", "index")}
    delta["year_total_pct"] = after["year_total"]["production"] / before["year_total"]["production"] * 100 - 100
    return {"before": before, "after": after, "changed": changed, "delta": delta}


def compare(lead_months: int | None = None) -> dict:
    """정의된 시나리오 전부를 한 표로.

    반환
      months      ["2027-01", ..., "2027-12"]
      baseline    기준선 생산(대) 12개
      scenarios   [{"id", "label", "production", "index", "abs_index", "year_total_index", "prebuy_units",
                    "first_month_below_band": index가 100 - band_pct 아래로 처음 내려가는 달 또는 None}]
      spread      달마다 시나리오 간 index의 [최소, 최대]
    """
    results = [run(s["id"], lead_months=lead_months) for s in scenarios.load()["scenarios"]]
    months, base_values = results[0]["months"], results[0]["baseline"]
    rows = []
    for result in results:
        threshold = 100 - result["band"]["pct"]
        first_below = next((m for m, idx in zip(months, result["index"]) if idx < threshold), None)
        rows.append({
            "id": result["scenario"]["id"], "label": result["scenario"]["label"],
            "production": result["production"], "index": result["index"], "abs_index": result["abs_index"],
            "year_total_index": result["year_total"]["index"], "prebuy_units": result["derived"]["prebuy_units"],
            "first_month_below_band": first_below,
        })
    spread = [[min(values), max(values)] for values in zip(*(r["index"] for r in results))]
    return {"months": months, "baseline": base_values, "scenarios": rows, "spread": spread}

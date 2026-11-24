"""한국어 답변에 표시할 수치와 근거를 도구 반환값에서만 가져온다."""
from __future__ import annotations

from .agent_conditions import RATIO_PARAMS


def num(x, digits=1):
    return f"{x:,.{digits}f}".rstrip("0").rstrip(".") if digits else f"{x:,.0f}"


def cards(result, claims=True):
    lines = []
    kind = {"FACT": "사실", "ESTIMATE": "추정", "ASSUMPTION": "가정"}
    available = [c for c in result["cards"] if "error" not in c]
    for card, cite in zip(available, result["citations"]):
        mark = " · 원문 재확인 전" if card.get("verification") == "snippet_only" else ""
        url = card.get("url") or ""
        if url.startswith(("https://", "http://")) and cite.endswith(url):
            cite = f"{cite.removesuffix(url)}[원문](<{url}>)"
        if claims:
            lines.append(f"- {kind[card['kind']]}{mark} · {card['claim_ko']}  \n  {cite}")
        else:
            lines.append(f"- {cite}{mark}")
    return "\n".join(lines) or "해당하는 저장 근거가 없습니다."


def observed(r):
    p, s, inv = r["production"], r["sales"], r["inventory"]
    text = [
        f"{p['months'][0]}~{p['months'][-1]} 일본 내 생산지수는 {p['index']}, 제조사 판매지수는 {s['index']}입니다.",
        f"생산은 {p['reading']}입니다. 평년 범위는 {p['normal_range_index'][0]}~{p['normal_range_index'][1]}입니다. 제조사 판매에는 수입분도 들어갑니다.",
        f"{inv['month']} 제조사 재고는 당월 판매의 {inv['cover_months']}개월분입니다. {inv['basis']}.",
    ]
    imports = r["imports"].get("ytd")
    if imports:
        text.append(f"{imports['months'][0]}~{imports['months'][-1]} 완제품 수입은 전년 동기보다 "
                    f"{num(imports['increase_units'], 0)}대 늘었고 그중 중국산 증가분은 {num(imports['increase_from_china_units'], 0)}대입니다.")
    return "\n\n".join(text)


def imports(r):
    data = r["imports"]
    ytd = data.get("ytd")
    if ytd:
        return (f"{ytd['months'][0]}~{ytd['months'][-1]} 일본의 완제품 에어컨 수입은 전년 동기보다 "
                f"{num(ytd['increase_units'], 0)}대 늘었습니다. 그중 중국산 증가분이 {num(ytd['increase_from_china_units'], 0)}대입니다.")
    return (f"{data['months'][0]}~{data['months'][-1]} 일본의 완제품 수입은 {num(data['sum'], 0)}대입니다. "
            f"이 기간 중국산 비중은 {data['china_share_pct']}%입니다.")


def forecast(r):
    annual = r["year_total"]
    lines = [f"{r['scenario']['label']}의 {r['months'][0][:4]}년 일본 내 생산은 {num(annual['production'], 0)}대, "
             f"평년 대비 지수는 {annual['index']:.2f}입니다. 시나리오의 가정은 미검증입니다."]
    if r.get("abs_tonnes") is not None:
        lines.append("사용자가 주신 발주시차와 대당 ABS 사용량을 적용한 일본 내 생산 연동 소재량입니다. 회사별 판매량은 공개 자료에 없습니다.")
    columns = ["발주월·생산월", "해당 월 일본 생산(대)", "생산지수"]
    if r.get("abs_index") is not None:
        columns.append("발주월 ABS 지수")
    if r.get("abs_tonnes") is not None:
        columns.append("발주월 ABS(톤)")
    lines.append("| " + " | ".join(columns) + " |\n|" + "---|" * len(columns))
    for i, month in enumerate(r["months"]):
        row = [month, num(r["production"][i], 0), num(r["index"][i])]
        for name in ("abs_index", "abs_tonnes"):
            if r.get(name) is not None:
                row.append(num(r[name][i], 2))
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines[:1]) + "\n\n" + "\n".join(lines[1:])


def comparison(r):
    lines = ["시나리오별 연간 일본 내 생산지수입니다. 각 경로의 선구매·반동은 미검증 가정입니다.",
             "| 시나리오 | 연간 생산지수 | 생산지수가 축소선 아래로 내려가는 첫 달 |",
             "|---|---:|---|"]
    for s in r["scenarios"]:
        month = s.get("first_month_below_band") or "계산 기간에 없음"
        lines.append(f"| {s['label']} | {s['year_total_index']:.2f} | {month} |")
    return lines[0] + "\n\n" + "\n".join(lines[1:])


def annual_units(projections):
    """연간 생산 대수와 지수를 run_forecast에서 함께 가져온다."""
    for result in projections:
        if "error" in result:
            return render("run_forecast", result)
    year = projections[0]["months"][0][:4]
    lines = [f"{year}년 일본 내 생산 전망입니다. 경로별 선구매·반동은 미검증 가정입니다.",
             "| 시나리오 | 연간 생산(대) | 평년 대비 생산지수 |", "|---|---:|---:|"]
    for result in projections:
        total = result["year_total"]
        lines.append(f"| {result['scenario']['label']} | {num(total['production'], 0)} | {total['index']:.2f} |")
    return lines[0] + "\n\n" + "\n".join(lines[1:])


def _assumption_value(param, value, previous=None):
    if param == "rebound_start":
        year, month = value.split("-")
        prefix = "" if previous and previous[:4] == year else f"{year}년 "
        return f"{prefix}{int(month)}월"
    if param in RATIO_PARAMS:
        return f"{value * 100:g}%"
    if param == "payback_months":
        return f"{value}개월"
    if param == "band_pct":
        return f"{value:g}%"
    return str(value)


def what_if(r):
    after = r["after"]
    labels = {p["param"]: p["label"] for p in after["assumptions"]}
    intro = f"{after['scenario']['label']} 시나리오의 미검증 가정입니다."
    changes = []
    condition = "기본 가정을 적용하면"
    for c in r["changed"]:
        param = c["param"]
        label = labels[param]
        old = _assumption_value(param, c["before"])
        new = _assumption_value(param, c["after"], c["before"])
        changes.append(f"- {label} · {old} → {new}")
        if param == "rebound_start":
            verb = "늦추면" if c["after"] > c["before"] else "앞당기면"
            condition = f"{label}을 {old}에서 {new}로 {verb}"
        else:
            condition = f"{label} 값을 {old}에서 {new}로 바꾸면"
    if len(changes) > 1:
        condition = "아래 가정을 함께 바꾸면"

    old_index = f"{r['before']['year_total']['index']:.2f}"
    new_index = f"{after['year_total']['index']:.2f}"
    particle = "으로" if new_index[-1] in "036" else "로"
    index = (f"{old_index}에서 {new_index}{particle} 바뀌고" if old_index != new_index
             else f"표시 자릿수에서 변경 전후 모두 {new_index}이고")
    pct = r["delta"]["year_total_pct"]
    if pct > 0:
        production = f"+{pct:.2f}% 늘어요."
    elif pct < 0:
        production = f"줄어요({pct:.2f}%)."
    else:
        production = f"그대로예요(변화율 {pct:.2f}%)."
    summary = f"{intro} {condition} 연간 생산지수는 {index}, 연간 생산량은 {production}"
    return summary + ("\n\n" + "\n".join(changes) if len(changes) > 1 else "")


def _distinguishability(r):
    """묶음은 현재 관측값으로, 첫 공표월은 아직 판별할 수 없는 가정 축으로 읽는다."""
    labels = {s["id"]: s["label"] for s in r["scenarios"]}
    tied = [group for group in r["indistinguishable"] if len(group) > 1]
    as_of = r["as_of"]["production"]
    if len(tied) == 1 and len(tied[0]) == len(labels):
        text = f"{as_of} 생산 실적으로는 {len(labels)}개 시나리오를 서로 구분할 수 없어요."
    elif tied:
        groups = [" · ".join(labels[sid] for sid in group) for group in tied]
        text = f"{as_of} 생산 실적으로는 다음 묶음 안의 시나리오를 서로 구분할 수 없어요. " + " / ".join(groups) + "."
    else:
        text = f"{as_of} 생산 실적에서 관측 가능한 가정을 기준으로 시나리오를 구분했어요."
    if not any(s["compatible"] for s in r["scenarios"]):
        text += " 적용한 가정과 관측값이 일치하는 시나리오가 없어요."
    release = min((a["distinguishable_from"] for a in r["axes"]
                   if a["status"] == "구분 불가" and a["distinguishable_from"]), default=None)
    if release:
        text += f" 아직 구분되지 않은 가정을 확인할 첫 실적 공표월은 **{release}**입니다."
    return text


def scenario_fit(r):
    lines = [_distinguishability(r), "", "| 가정 | 현재 판별 상태 | 판별 가능한 첫 실적 공표월 |", "|---|---|---|"]
    for axis in r["axes"]:
        when = axis["distinguishable_from"] or ("해당 없음" if axis["status"] == "관측으로 좁혀짐" else "시점 미정")
        lines.append(f"| {axis['label']} | {axis['status']} | {when} |")
    return "\n".join(lines)


def reduction_schedule(r, months):
    rows = r["scenarios"]
    first = min((s["reduce_order_from"] for s in rows if s["reduce_order_from"]), default=None)
    if first:
        names = ", ".join(s["label"] for s in rows if s["reduce_order_from"] == first)
        summary = f"가장 이른 축소 시작 발주월은 {names} 시나리오의 **{first}**입니다."
    elif any(s["window_index"] is None for s in rows):
        summary = "현재 자료로 확인할 수 있는 축소 시작 발주월이 없어요."
    else:
        summary = "모든 시나리오에서 계산 기간에 축소를 시작할 발주월이 없어요."
    lines = [f"{summary} 발주시차 {r['lead_months']}개월을 적용했어요. " + _distinguishability(r),
             "", "| 시나리오 | 축소 시작 발주월 |", "|---|---|"]
    for row in rows:
        month = row["reduce_order_from"] or ("계산 불가" if row["window_index"] is None else "계산 기간에 없음")
        lines.append(f"| {row['label']} | {month} |")
    window = 3  # judge.now는 발주시차 뒤 연속 세 달의 지수를 평균한다.
    definition = f"축소 시작 발주월은 해당 발주에 대응하는 생산 {window}개월 평균지수가 축소 기준선 이하가 되는 첫 발주월"
    offset = r["lead_months"] + window
    if len(months) >= offset:
        limit = f"생산 경로는 {months[-1]}까지여서 이 시차로 검사할 수 있는 마지막 발주월은 {months[-offset]}이에요."
    else:
        limit = "현재 자료로는 마지막 발주월을 확인할 수 없어요."
    lines.extend(["", f"{definition}이며, {limit}"])
    return "\n".join(lines)


def judge_overview(r, *, user_band=False):
    summary = f"{r['order_month']} 발주 판정은 **{r['decision']['now'] or '판정 보류'}**입니다."
    indices = {s["window_index"] for s in r["scenarios"]}
    if len(indices) == 1 and None not in indices:
        summary += f" 모든 시나리오의 평균지수는 **{next(iter(indices)):.1f}**입니다."
    context = f"{r['as_of']['production']} 생산 실적 · 발주시차 {r['lead_months']}개월"
    rules = {(s.get("band_pct"), s.get("advance_threshold")) for s in r["scenarios"]}
    if len(rules) == 1:
        band, threshold = next(iter(rules))
        if band is not None and threshold is not None:
            context += f" · 판정 폭 {str(band).removesuffix('.0')}%, {str(threshold).removesuffix('.0')} 이상이면 앞당김"
    if user_band:
        context += " · 판정 폭은 사용자 가정"
    summary += f" ({context})"
    header = "| 시나리오 | 평균지수 | 준비 판정 | 축소 시작 발주월 |"
    separator = "|---|---:|---|---|"
    per_scenario = len(rules) > 1
    if per_scenario:
        header += " 판정 폭 | 앞당김 기준선 |"
        separator += "---:|---:|"
    lines = [header, separator]
    for s in r["scenarios"]:
        index = f"{s['window_index']:.1f}" if s["window_index"] is not None else "계산 불가"
        line = f"| {s['label']} | {index} | {s['action_now'] or '판정 보류'} | {s.get('reduce_order_from') or '계산 기간에 없음'} |"
        if per_scenario:
            band, threshold = s.get("band_pct"), s.get("advance_threshold")
            band_text = str(band).removesuffix(".0") + "%" if band is not None else "미확인"
            threshold_text = str(threshold).removesuffix(".0") if threshold is not None else "미확인"
            line += f" {band_text} | {threshold_text} |"
        lines.append(line)
    return summary + "\n\n" + "\n".join(lines) + "\n\n지수는 소수 첫째 자리로 표시하며, 판정에는 반올림 전 값을 사용합니다."


def judge(r):
    if r["needs"]:
        return "소재 발주시차가 필요합니다. 수지 발주가 일본 에어컨 생산보다 몇 달 앞서는지 알려 주세요."
    lines = [judge_overview(r), r["decision"]["basis"]]
    axes = [x for x in r["axes"] if x["status"] == "구분 불가"]
    if axes:
        labels = ", ".join(a["label"] for a in axes)
        dates = sorted({a["distinguishable_from"] for a in axes if a["distinguishable_from"]})
        lines.append("아직 구분되지 않는 가정은 " + labels + "입니다. 판별 가능한 첫 실적 공표월은 " + ", ".join(dates) + "입니다.")
    lines.append("판정 폭과 일본 내 생산 몫을 바꾸면 결론이 달라질 수 있습니다.")
    return "\n\n".join(lines)


def render(name, r):
    if "error" in r:
        return f"도구가 계산을 완료하지 못했습니다. {r['error']}"
    if name in ("get_evidence", "search_evidence"):
        return cards(r)
    if name == "observed_signals":
        return observed(r)
    if name == "compare_scenarios":
        return comparison(r)
    if name == "run_forecast":
        return forecast(r)
    if name == "judge_now":
        return judge(r)
    if name == "what_if":
        return what_if(r)
    if name == "judge_replay":
        return "실적 기준월별 발주 판단입니다. 각 행은 해당 시점까지의 관측으로 계산했습니다.\n\n" + "\n".join(
            f"- {s['as_of']} · 생산지수 {s['production_index']} ({s['reading']}) · {s['decision']}" for s in r["steps"])
    if name == "lookup_series":
        lines = [f"{r['label']} · {r.get('partner') or ''} {r['caution']}"]
        lines += [f"- {row['month']} · {num(row['value'], 2)}{r['unit']}" for row in r["rows"]]
        if not r["rows"]:
            if r.get("first_month") and r.get("last_month"):
                lines.append(f"해당 기간 값이 없습니다. 보유 기간은 {r['first_month']}~{r['last_month']}입니다.")
            else:
                lines.append("해당 귀속월까지 집계된 자료가 없습니다.")
        return "\n".join(lines + r.get("citations", []))
    if name == "calendar_events":
        regions = {"Japan": "일본", "China": "중국"}
        marks = {"source": "출처 확인", "computed": "달력에서 계산", False: "미검증 일정"}
        return "\n".join(f"- {e['name']} · {regions.get(e['region'], e['region'])} · {e['start']}~{e['end']} · " +
                         marks.get(e["verified"], "검증 상태 미확인") for e in r["events"]) or "해당 일정이 없습니다."
    if name == "list_scenarios":
        lines = [f"- {s['id']} · {s['label']}" for s in r["scenarios"]]
        lines += [f"- {p['label']} ({p['param']}) · 기본 {p['default']} · 범위 {p['range']} · 미검증 가정" for p in r["parameters"]]
        return "\n".join(lines)
    raise ValueError(f"표시할 수 없는 도구 {name}")

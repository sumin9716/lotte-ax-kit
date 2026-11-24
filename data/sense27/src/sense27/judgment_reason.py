"""judge_now가 반환한 판정과 생산 구간을 구매 담당자에게 설명한다."""

from collections import defaultdict
from decimal import Decimal


_AXIS_NAMES = {"remaining_excess_rate": "시장 초과율", "domestic_share_up": "일본 내 생산 몫",
               "payback_ratio": "선구매 비율", "rebound_start": "반동 시작월"}


def _groups(rows, *fields):
    groups = defaultdict(list)
    for row in rows:
        groups[tuple(row[field] for field in fields)].append(row)
    return groups


def _names(rows, all_rows):
    if len(rows) == len(all_rows):
        return "모든 시나리오"
    return "·".join(f"‘{row['label']}’" for row in rows)


def _order(a, b):
    return (a > b) - (a < b)


def _limit_text(limit, indices):
    short = format(limit, ".15g")
    if all(_order(Decimal(str(index)), Decimal(short)) == _order(index, limit) for index in indices):
        return short
    return str(limit)


def _index_text(index, limits, bounds):
    """반올림한 지수와 기준선도 원값의 대소·등호 관계를 그대로 읽을 수 있게 한다."""
    for places in range(1, 18):
        shown = f"{index:.{places}f}"
        if all(_order(float(shown), round(limit, places)) == _order(index, limit)
               and _order(Decimal(shown), Decimal(bound)) == _order(index, limit)
               for limit, bound in zip(limits, bounds)):
            return shown
    return str(index)


def _comparison(rows, all_rows, lead):
    action = rows[0]["action_now"]
    clauses = []
    for (start, end, band, high, low), members in _groups(
        rows, "window_start", "window_end", "band_pct", "advance_threshold", "reduce_threshold"
    ).items():
        limits = {"앞당김": (high,), "유지": (high, low), "축소": (low,)}[action]
        indices = [r["window_index"] for r in members]
        bounds = [_limit_text(limit, indices) for limit in limits]
        values = []
        for (index,), matching in _groups(members, "window_index").items():
            shown = _index_text(index, limits, bounds)
            values.append((_names(matching, all_rows), shown))
        if len(values) == 1:
            name, shown = values[0]
            averages = f"{name}의 석 달 평균지수는 {shown}이며,"
        else:
            averages = "석 달 평균지수는 " + ", ".join(f"{name} {shown}" for name, shown in values) + "이며, 모두"
        if action == "유지":
            relation = f"앞당김 기준선 {bounds[0]}보다 낮고 축소 기준선 {bounds[1]}보다 높아"
        elif action == "앞당김":
            relation = f"앞당김 기준선 {bounds[0]} 이상이라"
        else:
            relation = f"축소 기준선 {bounds[0]} 이하라"
        clauses.append(f"발주시차 {lead}개월로 정한 {start}~{end} 생산 구간에서 "
                       f"{averages} 판정 폭 {band}%의 {relation}")
    return ", ".join(clauses) + f" {action}입니다."


def _observations(result):
    rows, axes = result["scenarios"], result["axes"]
    names = {row["id"]: row["label"] for row in rows}
    narrowed = [_AXIS_NAMES.get(a["param"], a["label"]) for a in axes if a["status"] == "관측으로 좁혀짐"]
    tied = [group for group in result["indistinguishable"] if len(group) > 1]
    if not narrowed:
        observation = "현재 실적으로 좁힐 수 있는 가정이 없으며"
    elif len(tied) == 1 and set(tied[0]) == names.keys():
        common = "·".join(narrowed) + "에 적용한 값"
        if not all(row["compatible"] for row in rows):
            observation = common + "은 시나리오마다 같고 관측 기준값과 차이가 있으며"
        elif result["decision"]["now"] == "갈림":
            dependency = "평균지수" if len({r["band_pct"] for r in rows}) == 1 else "판정 조건"
            observation = common + f"이 같아도 시나리오별 {dependency}에 따라 판정이 갈리며"
        else:
            observation = common + "이 같아 현재 실적으로는 시나리오를 구분할 수 없고"
    elif tied:
        groups = ["·".join(f"‘{names[sid]}’" for sid in group) for group in tied]
        observation = "관측으로 좁힌 가정의 적용값은 " + ", ".join(groups) + "의 각 묶음 안에서 같으며"
    else:
        observation = "관측으로 좁힌 가정의 적용값이 시나리오마다 다르며"

    pending = [a for a in axes if a["status"] == "구분 불가" and a["distinguishable_from"]]
    if pending:
        release = min(a["distinguishable_from"] for a in pending)
        labels = [_AXIS_NAMES.get(a["param"], a["label"]) for a in pending if a["distinguishable_from"] == release]
        which = "·".join(labels[:2])
        evidence = f"{which} 가정을 대조할 첫 실적은 {release}에 공표되며"
    else:
        evidence = "가정을 대조할 첫 실적의 공표월은 제시되지 않았으며"
    pairs = [p["data_available"] for p in result["distinguishable_from"] if p["data_available"]]
    timing = (f"전망 경로 간 월별 지수 차이가 판정 폭을 처음 넘는 달의 실적은 {min(pairs)}에 공표됩니다"
              if pairs else "계산 기간에는 월별 지수 차이가 판정 폭을 넘는 시나리오 쌍이 없습니다")
    return f"{observation}, {evidence} {timing}."


def _reductions(rows):
    starts = [row for row in rows if row["reduce_order_from"]]
    first_orders = [f"{_names(group, rows)}의 첫 축소 발주월은 {month}"
                    for (month,), group in _groups(starts, "reduce_order_from").items()]
    others = [row for row in rows if not row["reduce_order_from"]]
    if not others:
        return "이고, ".join(first_orders) + "입니다."
    checked = []
    for (until,), group in _groups(others, "reduce_checked_until").items():
        who = "나머지 시나리오" if starts and len(group) == len(others) else _names(group, rows)
        if until:
            checked.append(f"{who}에서 {until} 발주까지 축소 판정이 없")
        else:
            checked.append(f"{who}에서 축소 여부를 검사할 생산 구간이 없")
    return "이고, ".join([*first_orders, "고, ".join(checked) + "습니다."])


def reason_lines(result: dict) -> list[str]:
    """추가 조회 없이 이번 judge_now 결과의 판정 이유를 합쇼체 문장으로 반환한다."""
    if "error" in result:
        return ["도구에서 판정 결과를 받지 못했습니다.", f"오류 내용은 다음과 같습니다({result['error']})."]
    if result["needs"]:
        labels = {a["param"]: a["label"] for a in result["axes"]}
        labels["lead_months"] = "발주시차"
        missing = ", ".join(labels[key] for key in result["needs"])
        return ["발주 판단을 보류합니다.", f"대상 생산 구간의 평균지수를 구하는 데 필요한 입력은 {missing}입니다."]
    if result["decision"]["now"] is None:
        return ["발주 판단을 보류합니다.", "해당 발주에 필요한 석 달의 생산 전망을 모두 확보할 수 없습니다."]

    rows = result["scenarios"]
    lines = [_comparison(group, rows, result["lead_months"]) for group in _groups(rows, "action_now").values()]
    observation = _observations(result)
    if len(lines) == 3:
        # 세 판정이 모두 나오면 마지막 판정과 관측 근거를 한 문장으로 연결한다.
        lines[-1] = lines[-1].removesuffix("입니다.") + "이며, " + observation
    else:
        lines.append(observation)
    if result["decision"]["now"] == "갈림":
        lines.append("발주시차에 따라 생산 구간이, 판정 폭에 따라 기준선이 달라지며, "
                     + _reductions(rows))
    else:
        lines.append("발주시차를 바꾸면 대상 생산 구간이, 판정 폭을 바꾸면 기준선이 달라집니다.")
        lines.append(_reductions(rows))
    return lines

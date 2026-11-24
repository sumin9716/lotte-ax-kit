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


def _comparisons(rows, lead, *, user_band):
    lines = []
    for (start, end), window in _groups(rows, "window_start", "window_end").items():
        if start and end:
            scope = "" if len(window) == len(rows) else _names(window, rows) + "의 "
            lines.append(f"발주시차가 {lead}개월일 때 {scope}대상 생산 기간은 {start}~{end}입니다.")
        for (action, band, high, low), members in _groups(
            window, "action_now", "band_pct", "advance_threshold", "reduce_threshold"
        ).items():
            limits = {"앞당김": (high,), "유지": (high, low), "축소": (low,)}[action]
            indices = [row["window_index"] for row in members]
            bounds = [_limit_text(limit, indices) for limit in limits]
            for (index,), matching in _groups(members, "window_index").items():
                shown = _index_text(index, limits, bounds)
                lines.append(f"{_names(matching, rows)}의 석 달 평균지수는 {shown}입니다.")
            if action == "유지":
                relation = f"앞당김 기준선 {bounds[0]}보다 낮고 축소 기준선 {bounds[1]}보다 높아"
            elif action == "앞당김":
                relation = f"앞당김 기준선 {bounds[0]} 이상이므로"
            else:
                relation = f"축소 기준선 {bounds[0]} 이하이므로"
            conclusion = f"{relation} {action}입니다."
            band_text = f"판정 폭 {band}%"
            if user_band:
                band_text = f"사용자 가정을 반영한 {band_text}"
            sentence = f"{band_text}에서 {conclusion}"
            # 경계 근처에서 소수를 길게 읽을 때는 적용한 폭을 먼저 말한다.
            if len(sentence) > 60:
                lines.append(f"{band_text}를 적용했습니다.")
                lines.append(conclusion)
            else:
                lines.append(sentence)
    return lines


def _observations(result):
    rows, axes = result["scenarios"], result["axes"]
    names = {row["id"]: row["label"] for row in rows}
    narrowed = [_AXIS_NAMES.get(a["param"], a["label"]) for a in axes if a["status"] == "관측으로 좁혀짐"]
    tied = [group for group in result["indistinguishable"] if len(group) > 1]
    lines = []
    if not narrowed:
        lines.append("현재 실적으로 좁힐 수 있는 가정이 없습니다.")
    elif len(tied) == 1 and set(tied[0]) == names.keys():
        lines.append(f"{'·'.join(narrowed)}에 적용한 값은 모든 시나리오에서 같습니다.")
        if not all(row["compatible"] for row in rows):
            lines.append("적용한 값과 관측 기준값에 차이가 있습니다.")
        lines.append("지금까지의 실적으로는 시나리오를 서로 구분할 수 없습니다.")
    else:
        for group in tied:
            labels = "·".join(f"‘{names[sid]}’" for sid in group)
            lines.append(f"{labels}에는 관측으로 좁힌 가정의 적용값이 같습니다.")
        if not tied:
            lines.append("관측으로 좁힌 가정의 적용값이 시나리오마다 다릅니다.")
    if result["decision"]["now"] == "갈림":
        lines.append("이번 발주 판정은 시나리오에 따라 갈립니다.")

    pending = [a for a in axes if a["status"] == "구분 불가" and a["distinguishable_from"]]
    if pending:
        release = min(a["distinguishable_from"] for a in pending)
        labels = [_AXIS_NAMES.get(a["param"], a["label"]) for a in pending if a["distinguishable_from"] == release]
        which = "·".join(labels[:2])
        lines.append(f"{which} 가정을 대조할 첫 실적의 공표 예상월은 {release}입니다.")
    else:
        lines.append("가정을 대조할 첫 실적의 공표월은 제시되지 않았습니다.")
    pairs = [p["data_available"] for p in result["distinguishable_from"] if p["data_available"]]
    if pairs:
        lines.append(f"시나리오 간 월별 지수 차이가 판정 폭을 처음 넘는 달의 실적은 {min(pairs)}에 공표될 예정입니다.")
    else:
        lines.append("계산 기간에는 월별 지수 차이가 판정 폭을 넘는 시나리오 쌍이 없습니다.")
    lag = result.get("observed", {}).get("publication_lag_months", {}).get("production")
    if (pending or pairs) and lag is not None:
        lines.append(f"생산 실적의 공표 시차 {lag}개월을 적용해 공표월을 추정했습니다.")
    return lines


def _reductions(rows):
    starts = [row for row in rows if row["reduce_order_from"]]
    lines = [f"{_names(group, rows)}의 첫 축소 발주월은 {month}입니다."
             for (month,), group in _groups(starts, "reduce_order_from").items()]
    others = [row for row in rows if not row["reduce_order_from"]]
    for (until,), group in _groups(others, "reduce_checked_until").items():
        who = "나머지 시나리오" if starts and len(group) == len(others) else _names(group, rows)
        if until:
            lines.append(f"{who}에서 {until} 발주까지 축소 판정이 없습니다.")
        else:
            lines.append(f"{who}에서 축소 여부를 검사할 생산 구간이 없습니다.")
    return lines


def reason_lines(result: dict) -> list[str]:
    """추가 조회 없이 이번 judge_now 결과의 판정 이유를 합쇼체 문장으로 반환한다."""
    if "error" in result:
        return ["도구에서 판정 결과를 받지 못했습니다.", f"오류 내용은 다음과 같습니다({result['error']})."]
    if result["needs"]:
        labels = {a["param"]: a["label"] for a in result["axes"]}
        lines = ["발주 판단을 보류합니다."]
        for key in result["needs"]:
            if key == "lead_months":
                lines.append("대상 생산 기간을 정하려면 발주시차가 필요합니다.")
            else:
                lines.append(f"이 기준월에는 ‘{labels[key]}’ 관측값이 없습니다.")
        return lines
    if result["decision"]["now"] is None:
        return ["발주 판단을 보류합니다.", "해당 발주에 필요한 석 달의 생산 전망을 모두 확보할 수 없습니다."]

    rows = result["scenarios"]
    if any("window_start" not in row or "window_end" not in row for row in rows):
        # 생산 구간을 저장하기 전 대화에는 당시 도구의 설명만 인용한다.
        return [result["decision"]["basis"]]
    # judge_now는 변경된 가정의 이름을 basis 첫 문장에 기록한다. observed_hint는 관측값이다.
    basis = result["decision"]["basis"]
    condition = basis.partition("). ")[0]
    changed = condition if condition.startswith("사용자 가정에 따른 조건부 분석이에요(") else ""
    lines = _comparisons(rows, result["lead_months"], user_band="판정 폭(%)" in changed)
    for axis in result["axes"]:
        if axis["label"] in changed:
            name = _AXIS_NAMES.get(axis["param"], axis["label"])
            lines.append(f"{name}에 사용자가 정한 값을 적용했습니다.")
    lines.extend(_observations(result))
    lines.append("발주시차를 바꾸면 대상 생산 기간이, 판정 폭을 바꾸면 기준선이 달라집니다.")
    lines.extend(_reductions(rows))
    return lines

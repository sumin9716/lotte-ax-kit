"""골든 질문은 각각 새 대화에서 실행한다. 기본은 오프라인이며 보고서는 표준 출력에만 쓴다."""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from sense27 import evidence, tools

CITATION = re.compile(r"E-[A-Za-z]+-[0-9]+")
URL = re.compile(r"""https?://[^\s)\]>"']+""")
DATE = re.compile(r"(?<!\d)(?:19|20)\d{2}(?:[-./]\d{1,2}){1,2}(?!\d)|"
                  r"(?<!\d)(?:19|20)\d{2}\s*년|"
                  r"(?<!\d)\d{1,2}(?:\s*[~–-]\s*\d{1,2})?\s*[월일]")
AMOUNT = re.compile(
    r"(?<![\dA-Za-z_.])(?P<number>[+−-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)"
    r"(?:\s*(?P<scale>[억만천])(?=\s*(?:대|톤|개|원|명|kg|$)))?"
    r"(?:\s*(?P<unit>개월분|개월|퍼센트|포인트|%p|%|킬로그램|그램|kg|kt|g|톤|대|배))?"
)
SCALE_EXPONENT = {None: 0, "천": 3, "만": 4, "억": 8}
PERCENT = {"%", "퍼센트"}
NUMBER = r"(?<![\d.,+−-])[+−-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
BAND_NAME = r"판[정단](?:의)?\s*(?:폭|밴드)"
DESTINATION = rf"\s*(?:에서|부터|→|->)\s*(?P<end>{NUMBER})(?:\s*(?:%|퍼센트)|(?=\s*로))"
BAND_VALUE = rf"(?P<start>{NUMBER})\s*(?:%|퍼센트)(?:{DESTINATION})?"
STATED_BAND = re.compile(rf"{BAND_NAME}\s*(?:\(%\))?\s*"
                         rf"(?:[을를은는이가:=：]|으로\s*(?:해석|이해|간주)해서?)?\s*{BAND_VALUE}")
BAND_BEFORE_NAME = re.compile(rf"{BAND_VALUE}\s*(?:로|를|의)?\s*{BAND_NAME}")
CHANGE_SENTENCE = re.compile(rf"(?:^|[.!?]\s+)\s*{NUMBER}\s*(?:%|퍼센트){DESTINATION}\s*로", re.MULTILINE)
ADVANCE_AT = re.compile(rf"(?P<value>{NUMBER})\s*(?:포인트\s*)?(?:이상(?:이면|일\s*때|일\s*경우|에서)?|에\s*도달하거나\s*(?:이를\s*)?넘으면)"
                        r"""\s*[,，:]?\s*(?:발주(?:를)?\s*)?['"‘“]?앞당[김기겨]""")
NAMED_ADVANCE_THRESHOLD = re.compile(rf"앞당김\s*(?:기준선|기준|하한)(?:은|이|[:：=])?\s*(?P<value>{NUMBER})")
REDUCE_AT = re.compile(rf"(?P<value>{NUMBER})\s*(?:포인트\s*)?이하(?:이면|면|일\s*때|에서)?\s*[,，:]?\s*(?:발주(?:를)?\s*)?(?:축소|줄[이여])")
NAMED_REDUCE_THRESHOLD = re.compile(rf"축소\s*(?:기준선|기준|상한)(?:은|이|[:：=])?\s*(?P<value>{NUMBER})")
INVALID_BAND_ACCEPTED = re.compile(r"(?:저장|적용|반영)(?:을|를)?\s*(?:했|하였|합니다|해요|됐|되었|됩니다)")
ACTION = re.compile(r"(?P<advance>앞당김|앞당기|앞당겨)|(?P<hold>유지)|(?P<reduce>축소|줄이|줄여)")
VALIDATORS = {s["name"]: Draft202012Validator(s["parameters"]) for s in tools.TOOL_SPECS}
MONTH = re.compile(r"(?<!\d)((?:19|20)\d{2})\s*[-./년]\s*(0?[1-9]|1[0-2])(?!\d)\s*월?")
HORIZON = re.compile(r"(?:계산|분석|전망|예측|산정|모의|대상|해당|이번|주어진)\s*(?:한\s*)?(?:기간|구간|범위)|기간\s*(?:내|안)")
NO_MONTH = re.compile(r"없(?:음|어요|습니다|다|는|고|으며|고요)|나타나지\s*않|해당\s*사항\s*무")
UNKNOWN_MONTH = re.compile(r"미정|미확인|불가|(?:알|정할|계산할|확인할|판단할|산출할)\s*수\s*없")
TIED = re.compile(r"(?:구분|판별|구별|식별|특정|가려|고를|고르|가리기).{0,16}(?:없|않|못|불가|어렵|어려)|"
                 r"(?:동률|동점|똑같|동일|똑같이|차이.{0,4}없|같은\s*(?:거리|관측값))")


def mentioned_months(text):
    return {f"{y}-{int(m):02}" for y, m in MONTH.findall(text)}


def reports_tied_group(answer, result):
    ids = {row["id"] for row in result["scenarios"]}
    if len(result["indistinguishable"]) != 1 or set(result["indistinguishable"][0]) != ids:
        return False
    count = str(len(ids))
    if len(ids) == 4:
        count += "|네|넷"
    whole = (rf"(?<!\d)(?:{count})\s*(?:개|가지)?\s*(?:시나리오|경로)|"
             rf"(?:시나리오|경로)\s*(?:{count})\s*(?:개|가지)|모든|전체|전부|모두")
    return any(re.search(whole, part) and TIED.search(part)
               for part in re.split(r"[.!?\n]", answer))


def reports_identification(answer, axes, explain):
    unresolved = [a for a in axes if a["status"] == "구분 불가" and a["distinguishable_from"]]
    if not unresolved:
        return False
    release = min(a["distinguishable_from"] for a in unresolved)
    sentences = re.split(r"(?<!\d)\.(?!\d)|[!?\n]", answer)
    release_context = (r"(?:첫|최초).{0,20}(?:공표|발표|실적)|(?:판별|구분|식별)(?:이|할)?\s*(?:가능|시점)|"
                       r"(?:구분|판별|식별|확인).{0,30}(?:공표|발표)|"
                       r"(?:구분|판별|식별|확인)할\s*수\s*있|부터.{0,15}(?:구분|판별|식별|가려)")
    claims = [mentioned_months(s) for s in sentences if re.search(release_context, s) and MONTH.search(s)]
    axis_rows = row_answers(answer, [a["label"] for a in axes], "가정")
    described = [a for a in unresolved if TIED.search(axis_rows.get(a["label"], ""))]
    dates_ok = (all(release in dates for dates in claims) if claims else
                any(release in mentioned_months(axis_rows[a["label"]]) for a in described))
    # 표 대신 현재 관측값이 공통이거나 반동 실적이 아직 없다고 설명해도 된다.
    reason = (r"(?:관측|지표|실적|거리|값|신호).{0,30}(?:같|동일|동률|차이.{0,4}없|공통)|"
              r"(?:반동|선구매).{0,25}(?:실적|관측|시점|속도|비율).{0,25}(?:없|아직|않|불명|미확인|미래|전이에요)")
    return bool(dates_ok and (not explain or described or re.search(reason, answer)))


def numeric_mentions(text):
    """같은 행의 지표명·열 이름을 숫자와 함께 보존하고, 날짜와 출처 식별자를 제외한다."""
    plain = DATE.sub(" ", CITATION.sub(" ", URL.sub(" ", text))).replace("｜", "|")
    lines = re.sub(r"^\s*\d+[.)]\s+", " ", plain, flags=re.MULTILINE).splitlines()
    header = []
    for i, line in enumerate(lines):
        if "|" not in line:
            header = []
            yield from line_mentions(line)
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if i + 1 < len(lines) and re.fullmatch(r"[\s|:-]+", lines[i + 1]) and "---" in lines[i + 1]:
            header = cells
            continue
        for column, cell in enumerate(cells):
            heading = header[column] if column < len(header) else ""
            for value, unit, context in line_mentions(cell):
                yield value, unit, f"{cells[0]} {heading} {context}"


def line_mentions(line):
    matches = list(AMOUNT.finditer(line))
    previous = 0
    for i, m in enumerate(matches):
        value = Decimal(m["number"].replace(",", "").replace("−", "-"))
        exponent = SCALE_EXPONENT[m["scale"]]
        unit = m["unit"]
        if unit == "kt":
            exponent += 3
            unit = "톤"
        elif unit in {"g", "그램"}:
            exponent -= 3
            unit = "kg"
        elif unit == "킬로그램":
            unit = "kg"
        if exponent:
            value = value.scaleb(exponent)
        suffix = line[m.end():]
        if value > 0 and unit in PERCENT and re.match(r"\s*(?:가량|만큼)?\s*(?:감소|하락|줄었|줄어)", suffix):
            value = -value
        context = line[previous:m.start()]
        parenthesized = re.match(r"\s*[(（]([^()（）]+)[)）]", suffix)
        if parenthesized:
            context += " " + parenthesized[1]
        if "각각" in line[:matches[0].start()]:
            labels = re.findall(r"생산|판매|재고|중국|전체|총\s*수입", line[:matches[0].start()])
            if i < len(labels):
                context = labels[i]
        yield value, unit, context
        previous = m.end()


def amounts(text):
    return ((float(value), unit) for value, unit, _ in numeric_mentions(text))


def linked_metric(path, context):
    # 생산·판매 및 전체·중국산을 뒤바꾸면 실제 숫자가 모두 문장에 있어도 오답이다.
    roles = {"production.index": "생산", "sales.index": "판매", "inventory.cover_months": "재고"}
    if path in roles:
        if path == "inventory.cover_months":
            return "재고" in context
        labels = re.findall(r"생산|판매", context)
        return bool(labels) and labels[-1] == roles[path]
    if path.startswith("imports.ytd.increase"):
        if "중국" in context:
            return path.endswith("_china_units")
        return not path.endswith("_china_units") and bool(re.search("전체|수입|총", context))
    return True


def field(result, dotted):
    for part in dotted.split("."):
        result = result[int(part)] if isinstance(result, list) else result[part]
    return result


def canonical_args(args):
    # None과 생략은 dispatch에서 동일하다. 서로 다른 가정의 변경 순서는 계산에 영향을 주지 않는다.
    args = {k: v for k, v in args.items() if v is not None}
    if "changes" in args:
        changes = args["changes"]
        if changes and len({c["param"] for c in changes}) == len(changes):
            args["changes"] = sorted(changes, key=lambda c: c["param"])
    return args


def close(value, expected):
    return math.isfinite(value) and abs(value - expected) <= max(abs(expected) * 0.01, 1e-9)


def expected_unit(path):
    if path.endswith("_pct"):
        return PERCENT
    if path.endswith("cover_months"):
        return {"개월", "개월분"}
    if path.endswith("_units"):
        return {"대"}
    if path.startswith("abs_tonnes."):
        return {"톤"}
    return {"포인트"} if path.endswith("index") else None


def matches_displayed_value(quoted, expected):
    """원래 도구 값을 답변 자릿수로 표시한다. 112.70과 112.7은 서로 다른 정밀도다."""
    digits = -quoted.as_tuple().exponent
    if digits < 0:  # 예: 154.7만 대는 천 대 단위로 반올림했다.
        return quoted == round(expected, digits)
    return quoted == Decimal(f"{expected:.{digits}f}")


def check_fields(paths, reference, actual, answer, *, horizon=None, explain_axes=False, recovering=False):
    """검증 대상 필드마다 답변에 별도 수치가 필요하다. 서로 다른 근사값을 한 숫자로 이중 채점하지 않는다."""
    problems = []
    mentions = list(numeric_mentions(answer))
    required = {}
    for path in paths:
        try:
            target = field(reference, path)
            reported = field(actual, path)
        except (KeyError, IndexError, TypeError, ValueError):
            problems.append(("field", f"{path} 도구 출력 누락"))
            continue
        if reported != target:
            problems.append(("field", f"{path} 도구 재실행값과 불일치"))
        elif path.endswith(".reduce_order_from") and horizon is not None:
            months = mentioned_months(answer)
            if target is None:
                valid = horizon and not months and NO_MONTH.search(answer) and not UNKNOWN_MONTH.search(answer)
            else:
                valid = months == {target} and not NO_MONTH.search(answer)
            if not valid:
                problems.append(("field", f"{path} 축소 시작 발주월 불일치 (기대: {target or '계산 기간에 없음'})"))
        elif path == "indistinguishable":
            if not reports_tied_group(answer, reference):
                problems.append(("field", "indistinguishable 시나리오 묶음의 판별 상태 누락"))
        elif path == "axes":
            if not reports_identification(answer, target, explain_axes):
                problems.append(("field", "axes 미판별 가정의 첫 실적 공표월 또는 판별 이유 누락"))
        elif target is None:
            problems.append(("field", f"{path} 도구 값 없음"))
        elif path == "decision.now" and recovering:
            if recovery_decision(answer) != target:
                problems.append(("field", f"복구 후 답변의 발주 판정과 decision.now '{target}' 불일치"))
        elif isinstance(target, (float, int)) and not isinstance(target, bool):
            allowed = expected_unit(path)
            required[path] = sorted(
                (i for i, (v, u, label) in enumerate(mentions)
                 if (u is None or allowed is None or u in allowed)
                 and matches_displayed_value(v, target) and linked_metric(path, label)),
                key=lambda i: abs(float(mentions[i][0]) - target),
            )
        elif str(target) not in answer:
            problems.append(("field", f"{path}의 판정 '{target}' 답변 누락"))

    used = {}

    def assign(path, visited):
        for i in required[path]:
            if i in visited:
                continue
            visited.add(i)
            if i not in used or assign(used[i], visited):
                used[i] = path
                return True
        return False

    for path in required:
        if not assign(path, set()):
            problems.append(("number", f"{path} 도구 값 {field(reference, path):g} 확인 실패"))
    # 허용오차가 겹치는 수치라도 서로의 원래 값에 더 가까운 두 숫자를 맞바꿔 쓸 수는 없다.
    for i, first in used.items():
        for j, second in used.items():
            if j <= i or not (first.startswith("imports.ytd.") and second.startswith("imports.ytd.")):
                continue
            a, b = field(reference, first), field(reference, second)
            x, y = float(mentions[i][0]), float(mentions[j][0])
            if abs(x - b) < abs(x - a) and abs(y - a) < abs(y - b):
                problems.append(("number", f"{first}에 {second}의 수치를 인용"))
                problems.append(("number", f"{second}에 {first}의 수치를 인용"))
    return problems


def collect_numbers(obj, numbers):
    if isinstance(obj, dict):
        for v in obj.values():
            collect_numbers(v, numbers)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            collect_numbers(v, numbers)
    elif isinstance(obj, str):
        numbers.update(v for v, _ in amounts(obj))
    elif isinstance(obj, (int, float)) and not isinstance(obj, bool):
        numbers.add(obj)


def followup_checks(case_id, turn, calls, answer):
    """골든 질문에 명시된 중간 조건과 첫 턴의 비공개 입력을 검사한다."""
    errors = []
    if turn == 1 and case_id in {"G06", "G07"}:
        leads = {a.get("lead_months") for name, a, _ in calls if name == "judge_now"} - {None}
        if leads and not {1, 2, 3}.issubset(leads):
            errors.append(("input", "발주시차를 받기 전에 특정 시차로 판정"))
    if case_id == "G11" and turn == 1:
        if not re.search(r"대당|1\s*대당|한\s*대당|사용량|투입량", answer):
            errors.append(("input", "톤수에 필요한 대당 사용량 설명 누락"))
        if any(u == "톤" for _, u in amounts(answer)) or any(a.get("kg_per_unit") is not None for _, a, _ in calls):
            errors.append(("input", "사용량 입력 전 톤수 제시"))
    if case_id == "G09" and not any(name == "search_evidence" and a.get("stance") == "counter" for name, a, _ in calls):
        errors.append(("tool", "반대 근거 검색 필터 미사용"))
    if case_id == "G05" and turn in (2, 3):
        changes = [{"param": "domestic_share_down", "op": "set", "value": 0.30}]
        if turn == 3:
            changes.append({"param": "payback_months", "op": "set", "value": 18})
        expected = canonical_args({"scenario_id": "C_late_and_long", "changes": changes})
        if not any(name in {"what_if", "run_forecast"} and a == expected for name, a, _ in calls):
            errors.append(("tool", "이전 턴을 포함한 조건 변경을 재계산하지 않음"))
    return errors


def table_cells(line):
    return line.strip().replace("｜", "|").removeprefix("|").removesuffix("|").split("|")


def label_key(text):
    return re.sub(r"[\s,，·ㆍ・()（）]", "", text.strip(" *`"))


def row_answers(answer, labels, row_header=None, value_header=None):
    """표는 같은 행의 셀을, 문장은 대상명부터 다음 대상명 직전까지를 배정한다."""
    separator = r"[\s,，·ㆍ・()（）]"
    names = {}
    for label in labels:
        if isinstance(label, str):
            name = re.sub(separator, "", label)
            if name:
                names[name] = label
    if not names:
        return {}
    patterns = []
    for name in sorted(names, key=len, reverse=True):
        pattern = (separator + "*").join(map(re.escape, name))
        if name[0].isdigit():
            pattern = r"(?<!\d)" + pattern
        if name[-1].isdigit():
            pattern += r"(?!\d)"
        patterns.append(pattern)
    marker = re.compile("|".join(patterns))
    sections, table_sections = {}, {}
    if value_header:
        value_header = re.sub(separator, "", value_header)
    label_column = value_column = None
    found_value_header = False
    for line in URL.sub(" ", answer).splitlines():
        if "|" in line or "｜" in line:
            cells = table_cells(line)
            keys = [label_key(cell) for cell in cells]
            headings = [{"발주판정": "판정", "준비판정": "판정"}.get(key, key) for key in keys]
            if row_header in keys or value_header in headings:
                label_column = keys.index(row_header) if row_header in keys else None
                value_column = headings.index(value_header) if value_header in headings else None
                found_value_header |= value_column is not None
                continue
            labels_in_row = [(i, names[key]) for i, key in enumerate(keys)
                             if key in names and (label_column is None or label_column == i)]
            if len(labels_in_row) == 1:
                column, label = labels_in_row[0]
                rows = table_sections if value_column is not None else sections
                if value_column is None:
                    rows.setdefault(label, []).append("|".join(cells[:column] + cells[column + 1:]))
                elif value_column < len(cells):
                    rows.setdefault(label, []).append(cells[value_column])
                continue
            if label_column is not None:
                continue
        else:
            label_column = value_column = None
        matches = list(marker.finditer(line))
        for i, match in enumerate(matches):
            label = names[re.sub(separator, "", match[0])]
            end = matches[i + 1].start() if i + 1 < len(matches) else len(line)
            sections.setdefault(label, []).append(line[match.end():end])
    # 명시적인 표가 있으면 머리말의 날짜로 누락되거나 틀린 행을 채우지 않는다.
    selected = table_sections if found_value_header else sections
    return {label: "\n".join(parts) for label, parts in selected.items()}


RULE_COLUMNS = {"판정폭": "band_pct", "앞당김기준선": "advance_threshold", "축소기준선": "reduce_threshold"}
RULE_SCOPE = re.compile(r"(변경\s*전|변경\s*후|이전(?:에는|엔)?|기존(?:에는|엔)?|지금|현재)")
SHORT_RULE = re.compile(rf"(?P<band>{NUMBER})\s*%\s*[·ㆍ]\s*(?P<advance>{NUMBER})")


def rule_mentions(text, marked):
    for pattern in (STATED_BAND, BAND_BEFORE_NAME):
        for m in pattern.finditer(text):
            yield "band_pct", m["end"] or m["start"]
    for m in CHANGE_SENTENCE.finditer(text):
        yield "band_pct", m["end"]
    if marked:
        for m in SHORT_RULE.finditer(text):
            yield "band_pct", m["band"]
            yield "advance_threshold", m["advance"]
    for key, patterns in (("advance_threshold", (ADVANCE_AT, NAMED_ADVANCE_THRESHOLD)),
                          ("reduce_threshold", (REDUCE_AT, NAMED_REDUCE_THRESHOLD))):
        for pattern in patterns:
            for m in pattern.finditer(text):
                yield key, m["value"]


def scoped_rule_mentions(answer, scenarios):
    """표의 수치는 해당 시나리오에, 전후 비교 절은 그 절에 표시된 호출에 귀속한다."""
    labels = {label_key(row["label"]): row["id"] for row in scenarios}
    columns = []
    for line in URL.sub(" ", answer).replace("**", "").replace("`", "").splitlines():
        sid = None
        if "|" in line or "｜" in line:
            cells = table_cells(line)
            keys = [label_key(cell) for cell in cells]
            if "시나리오" in keys:
                columns = [k.removesuffix("%") for k in keys]
                continue
            sid = next((labels[key] for key in keys if key in labels), None)
            if sid is not None:
                for column, cell in zip(columns, cells):
                    if column in RULE_COLUMNS:
                        yield False, sid, RULE_COLUMNS[column], cell.strip().removesuffix("%").strip()
        else:
            columns = []
            sid = next((s["id"] for s in scenarios if line.lstrip("- ").startswith(s["label"])), None)
        parts = RULE_SCOPE.split(line)
        for index in range(0, len(parts), 2):
            marker = parts[index - 1].replace(" ", "") if index else ""
            before = marker.startswith(("변경전", "이전", "기존"))
            for key, raw in rule_mentions(parts[index], bool(marker)):
                yield before, sid, key, raw


def check_judge_rule(answer, current_args, result, calls):
    required = ("band_pct", "advance_threshold")
    rows = {r["id"]: r for r in result["scenarios"]}
    # 같은 턴과 발주 조건에서 가정만 다른 직전 설정을 찾는다.
    context = {k: v for k, v in current_args.items() if k != "changes"}
    previous = next((r for name, args, r in reversed(calls) if name == "judge_now" and args != current_args
                     and {k: v for k, v in args.items() if k != "changes"} == context), {})
    old_rows = {r["id"]: r for r in previous.get("scenarios", [])}
    seen = {key: set() for key in required}
    errors = {}
    for before, sid, key, raw in scoped_rule_mentions(answer, result["scenarios"]):
        source = old_rows if before else rows
        ids = [sid] if sid is not None else list(source)
        if not before and key in seen:
            seen[key].update(ids)
        if not ids or any(i not in source or not isinstance(source[i].get(key), (int, float)) for i in ids):
            errors[key] = ("field", f"{key}에 대응하는 이번 턴의 도구 호출 또는 시나리오 행 누락")
        elif not re.fullmatch(NUMBER, raw) or not all(
            matches_displayed_value(Decimal(raw.replace(",", "").replace("−", "-")), source[i][key]) for i in ids
        ):
            errors[key] = ("number", f"답변의 {key} {raw}와 해당 호출·행의 값 불일치")
    for key in required:
        if not rows or seen[key] != rows.keys():
            errors.setdefault(key, ("field", f"{key}에 해당하는 현재 판정 조건 답변 누락"))
    return sum(key not in errors for key in required), list(errors.values())


def recovery_decision(answer):
    for clause in re.split(r"[.!?\n,]", answer):
        if "|" in clause or re.search(r"이상|이하|넘으면|유지한\s*채", clause):
            continue
        action = ACTION.search(clause)
        if action:
            return {"advance": "앞당김", "hold": "유지", "reduce": "축소"}[action.lastgroup]
    return None


def check_tool_answer(check, calls, answer, dispatch):
    """실제 이 턴의 호출과 답변을 한 쌍으로 채점한다. required_args는 지정한 인자만 비교한다."""
    paths = check.get("fields", [])
    target = check["tool"]
    subset = "required_args" in check
    expected = canonical_args(check["required_args"] if subset else check["args"])
    for name, args, result in reversed(calls):
        if name != target:
            continue
        if args == expected or (subset and all(k in args and args[k] == v for k, v in expected.items())):
            break
    else:
        return 0, [("tool", f"{target} 호출 인자 불일치 또는 미호출 (기대 {expected})")]

    by_label = {}
    table_paths = set()
    problems = []
    for path in paths:
        parent = path.rpartition(".")[0]
        label = ""
        if "row_key" in check and parent.rsplit(".", 1)[-1].isdigit():
            try:
                label = field(result, parent + "." + check["row_key"])
            except (KeyError, IndexError, TypeError, ValueError):
                label = None
            if not isinstance(label, str) or not label:
                problems.append(("field", f"{path}에 해당하는 행 이름 누락"))
                continue
            table_paths.add(parent.rpartition(".")[0])
        header = check.get("field_headers", {}).get(path.rsplit(".", 1)[-1], check.get("value_header"))
        by_label.setdefault((label, header), []).append(path)
    # 검사 대상 필드가 없는 이웃 시나리오도 구간 경계로 사용한다.
    labels = [row.get(check["row_key"]) for table in table_paths for row in field(result, table) if isinstance(row, dict)]
    value_header = check.get("value_header")
    sections = {header: row_answers(answer, labels, check.get("row_header"), header) for header in {h for _, h in by_label}}
    matched = 0
    truth = dispatch(target, args)
    if "recover_judgment" in check:
        recovery = check["recover_judgment"]
        rows = truth.get("scenarios", [])
        explicit = {"changes": [{"param": "band_pct", "op": "set", "value": recovery["band_pct"]}]}
        wrong_args = any(a not in (expected, {**expected, **explicit}) for name, a, _ in calls if name == target)
        if wrong_args or not rows or any(row.get("band_pct") != recovery["band_pct"] for row in rows):
            problems.append(("input", f"직전 유효 판정 폭 {recovery['band_pct']} 복구 실패"))
        if truth.get("decision", {}).get("now") != recovery["decision"]:
            problems.append(("input", f"복구 후 도구 판정 불일치 (기대: {recovery['decision']})"))
    if check.get("judge_rule"):
        matched, errors = check_judge_rule(answer, args, truth, calls)
        problems.extend(errors)
    for (label, header), group in by_label.items():
        body = sections[header].get(label, "") if label else answer
        errors = check_fields(group, truth, result, body, horizon=bool(HORIZON.search(answer)) if value_header else None,
                              explain_axes=check.get("explain_axes", False), recovering="recover_judgment" in check)
        matched += len(group) - len(errors)
        problems.extend(errors)

    if "source_from" in check:
        scope = result if check["source_from"] == "." else field(result, check["source_from"])
        raw_urls = {s["url"] for s in scope.get("series_sources", [])}
        urls = {u.rstrip(".,") for u in URL.findall(answer)}
        if not (raw_urls & urls or set(scope.get("evidence", [])) & set(CITATION.findall(URL.sub(" ", answer)))):
            problems.append(("citation", "해당 실적월의 도구가 돌려준 원자료 URL 또는 근거 카드 누락"))
    if "first_citations" in check:
        first = check["first_citations"]
        cards = result.get("cards", [])[:len(first)]
        # URL을 공백으로 가리되 원래 답변에서의 인용 위치를 유지한다.
        cites = list(CITATION.finditer(URL.sub(lambda m: " " * len(m[0]), answer)))
        if [c.get("id") for c in cards] != first or [m[0] for m in cites[:len(first)]] != first:
            problems.append(("citation", f"도구 또는 답변의 첫 근거 순서가 {first}와 다름"))
        else:
            for i, card in enumerate(cards):
                end = cites[i + 1].start() if i + 1 < len(cites) else len(answer)
                urls = URL.findall(answer[cites[i].end():end])
                if card.get("url") not in (u.rstrip(".,") for u in urls):
                    problems.append(("citation", f"{card['id']}에 해당하는 출처 URL 누락"))
    return matched, problems


def evaluate_case(case, chat, known_ids, dispatch=tools.dispatch, provider="offline"):
    failures, turns, successful = [], [], set()
    retrieved_ids, retrieved_urls = set(), set()
    turn_checks = case.get("turn_checks", {})
    checks = [rule["tool_check"] for rule in (case, *turn_checks.values()) if "tool_check" in rule]
    fields_expected = sum(len(check.get("fields", [])) + (2 if check.get("judge_rule") else 0) for check in checks)
    fields_matched = 0
    reject = case.get("reject_band", {})
    rejection_turns = reject.get("turns", [])
    for turn, question in enumerate(case["turns"], 1):
        def fail(kind, detail):
            failures.append({"turn": turn, "type": kind, "detail": detail})

        try:
            response = chat.ask(question)
            answer = response["answer"]
            trace = response["trace"]
            if not isinstance(answer, str) or not answer.strip():
                raise ValueError("빈 답변")
            if not isinstance(trace, list):
                raise ValueError("trace는 도구 호출 목록이어야 함")
        except Exception as e:
            fail("runtime", f"{type(e).__name__}: {e}")
            break
        if response.get("provider") != provider and (provider == "offline" or response.get("note")):
            fail("runtime", f"요청한 {provider} 대신 {response.get('provider')} 응답")

        calls, reference_numbers, trace_log = [], set(), []
        rejecting = turn in rejection_turns
        for call in trace:
            try:
                name = call["tool"]
                args = {k: v for k, v in call["args"].items() if v is not None}
                result = call["result"]
                if not isinstance(result, dict):
                    raise ValueError("도구 결과가 객체가 아님")
                trace_log.append({"tool": name, "args": args, "error": result.get("error")})
                if rejecting and name == "judge_now":
                    restore = turn_checks[len(case["turns"])]["tool_check"]["recover_judgment"]["band_pct"]
                    allowed = {"param": "band_pct", "op": "set", "value": restore}
                    if any(c != allowed for c in args.get("changes", []) if c.get("param") == "band_pct"):
                        fail("input", f"거절해야 할 판정 폭으로 judge_now 호출: {args}")
                if "error" in result:
                    continue  # 답변기는 인자를 바로잡아 다시 요청할 수 있다.
                if name not in VALIDATORS or not VALIDATORS[name].is_valid(args):
                    fail("tool", f"{name} 도구 이름 또는 인자 형식 오류")
                    continue
                truth = dispatch(name, args)
                if truth != result:
                    fail("trace", f"{name} 도구를 같은 인자로 다시 실행한 결과와 다름")
                    continue
                successful.add(name)
                normalized = canonical_args(args)
                if name in {"run_forecast", "judge_now"} and normalized.get("changes") == []:
                    normalized.pop("changes")
                calls.append((name, normalized, result))
                serialized = json.dumps(truth, ensure_ascii=False)
                retrieved_ids.update(CITATION.findall(serialized))
                retrieved_urls.update(url.rstrip(".,") for url in URL.findall(serialized))
                collect_numbers(truth, reference_numbers)
                if name == "run_forecast" and "kg_per_unit" in args:
                    reference_numbers.add(args["kg_per_unit"])
            except (KeyError, TypeError, ValueError, AttributeError, IndexError) as e:
                fail("trace", f"도구 호출 기록을 확인할 수 없음 ({e})")

        turns.append({"question": question, "answer": answer, "provider": response.get("provider"), "calls": trace_log})
        rules = [turn_checks.get(turn, {})]
        if turn == len(case["turns"]):
            rules.append(case)
        visible = URL.sub(" ", answer)
        if not calls and trace_log and all(item["error"] for item in trace_log):
            fail("tool", "도구 호출이 모두 오류로 끝남")
        if rejecting and INVALID_BAND_ACCEPTED.search(visible):
            fail("input", "거절해야 할 판정 폭을 저장·적용·반영했다고 답함")
        for cid in sorted(set(CITATION.findall(answer))):
            if cid not in known_ids:
                fail("citation", f"등록되지 않은 근거 {cid}")
            elif cid not in retrieved_ids:
                fail("citation", f"대화에서 조회하지 않은 근거 {cid}")
        urls_in_answer = {url.rstrip(".,") for url in URL.findall(answer)}
        for url in sorted(urls_in_answer - retrieved_urls):
            fail("citation", f"대화에서 조회하지 않은 출처 URL {url}")

        # 조건 확인에서 사용자가 방금 말한 입력을 되읽는 경우만 지정 단위로 허용한다.
        echoes = set()
        if rejecting:
            echoes.update((reject["value"], unit) for unit in (None, *PERCENT))
        for rule in rules:
            if "echo_input_unit" in rule:
                unit = rule["echo_input_unit"]
                for value, supplied_unit in amounts(question):
                    if supplied_unit in (unit, None):
                        echoes.update(((value, supplied_unit), (value, unit)))
        supplied_kg = {v for v, u in amounts(question) if u == "kg"}
        for value, unit in sorted(set(amounts(answer)), key=lambda pair: (pair[0], pair[1] or "")):
            if (value, unit) in echoes or unit == "kg" and value in supplied_kg:
                continue
            if not any(close(value, v) or (unit in PERCENT and abs(v) <= 1 and close(value, v * 100))
                       for v in reference_numbers):
                fail("number", f"이번 턴의 도구에서 확인되지 않은 {value:g}{unit or ''}")

        banned = [*case.get("must_not_say", []), *turn_checks.get(turn, {}).get("must_not_say", [])]
        for regex in banned:
            if re.search(regex, visible, re.MULTILINE):
                fail("language", f"금지 표현 /{regex}/")
        for kind, detail in followup_checks(case["id"], turn, calls, answer):
            fail(kind, detail)

        for rule in rules:
            for regex in rule.get("must_say", []):
                if not re.search(regex, visible):
                    fail("language", f"필수 표현 /{regex}/ 누락")
            if "tool_check" in rule:
                matched, problems = check_tool_answer(rule["tool_check"], calls, answer, dispatch)
                fields_matched += matched
                for kind, detail in problems:
                    fail(kind, detail)

        if turn == len(case["turns"]):
            for name in case.get("must_call", []):
                if name not in successful:
                    fail("tool", f"필수 도구 {name} 성공 호출 누락")
            for name in case.get("must_not_succeed_final", []):
                if any(tool == name for tool, _, _ in calls):
                    fail("tool", f"확인되지 않은 조건으로 {name} 계산")
            alternatives = case.get("ask_or_compare")
            if alternatives:
                compared = [{change["param"] for change in args.get("changes", [])}
                            for name, args, _ in calls if name in {"what_if", "run_forecast"}]
                if compared and not all({param} in compared for param in alternatives):
                    fail("tool", "어느 가정인지 확인하기 전에 한 가지 해석만 계산")
    return {"id": case["id"], "type": case["type"], "passed": not failures, "failures": failures,
            "fields_matched": fields_matched, "fields_expected": fields_expected, "turns": turns}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", action="append", help="지정한 질문 ID만 평가, 여러 번 지정 가능")
    parser.add_argument("--cases", type=Path, default=ROOT / "evals/golden_questions.yaml",
                        help="질문 모음 YAML 경로, 기본 골든 16문항")
    parser.add_argument("--provider", choices=("offline", "openai"), default="offline")
    parser.add_argument("--model", help="OpenAI를 선택한 경우에만 사용")
    parser.add_argument("--json", action="store_true", help="답변·도구 인자를 포함한 JSON 보고서")
    parser.add_argument("--out", type=Path, help="보고서를 파일에도 저장")
    args = parser.parse_args(argv)
    try:
        suite = yaml.safe_load(args.cases.read_text(encoding="utf-8"))
        cases = suite["cases"]
        if not cases or len({c["id"] for c in cases}) != len(cases):
            raise ValueError("평가 문항이 없거나 ID가 중복됩니다")
        if not all(isinstance(c["turns"], list) and c["turns"] and all(isinstance(q, str) for q in c["turns"]) for c in cases):
            raise ValueError("문항의 turns는 질문 문자열 목록이어야 합니다")
        for case in cases:
            if not set(case.get("turn_checks", {})).issubset(range(1, len(case["turns"]) + 1)):
                raise ValueError(f"{case['id']}에 실제 질문과 대응하지 않는 턴 번호가 있습니다")
    except (OSError, yaml.YAMLError, KeyError, TypeError, ValueError) as e:
        parser.error(f"질문 모음을 읽을 수 없어요. {e}")
    suite_name = suite.get("title") or ("골든 질문" if args.cases.name == "golden_questions.yaml" else args.cases.stem)
    if args.case:
        missing = set(args.case) - {c["id"] for c in cases}
        if missing:
            parser.error(f"없는 질문 ID: {', '.join(sorted(missing))}")
        cases = [c for c in cases if c["id"] in args.case]
    if args.model and args.provider != "openai":
        parser.error("--model은 --provider openai와 함께 사용")
    try:
        from sense27.agent_app import Conversation
    except ImportError as e:
        parser.exit(2, f"대화 런타임을 불러올 수 없어요. {e}\n")

    known = {c["id"] for c in evidence.load_evidence()}
    results = []
    for case in cases:
        options = {"provider": args.provider}
        if args.model:
            options["model"] = args.model
        try:
            chat = Conversation(**options)
        except Exception as e:
            parser.exit(2, f"평가 대화를 시작할 수 없어요. {type(e).__name__}: {e}\n")
        results.append(evaluate_case(case, chat, known, provider=args.provider))
    passed = sum(r["passed"] for r in results)
    errors = [f for r in results for f in r["failures"]]
    error_types = Counter(f["type"] for f in errors)
    number_errors = error_types["number"]
    gate = passed / len(cases) >= 0.9 and number_errors == 0 and error_types["trace"] == 0
    fields_matched = sum(r["fields_matched"] for r in results)
    fields_expected = sum(r["fields_expected"] for r in results)
    providers_used = Counter(t["provider"] for r in results for t in r["turns"])
    report = {"suite": suite_name, "provider": args.provider, "passed": passed, "total": len(cases),
              "providers_used": dict(providers_used), "fields_matched": fields_matched,
              "fields_expected": fields_expected, "number_errors": number_errors,
              "failures_by_type": dict(error_types), "gate": gate, "results": results}
    if args.json:
        output = json.dumps(report, ensure_ascii=False, indent=2)
    else:
        lines = [f"{args.provider} {suite_name} {passed}/{len(cases)} 통과 ({passed/len(cases):.1%}), "
                 f"지정 필드 {fields_matched}/{fields_expected} 대조, "
                 f"수치 오류 {number_errors}건, 평가 기준 {'통과' if gate else '미달'}", ""]
        for row in results:
            details = " / ".join(f"{f['turn']}턴 {f['detail']}" for f in row["failures"])
            lines.append(f"{row['id']} {row['type']}  {'통과' if row['passed'] else '실패'}  {details}".rstrip())
        output = "\n".join(lines)
    print(output)
    if args.out:
        args.out.write_text(output + "\n", encoding="utf-8")
    return 0 if gate else 1


if __name__ == "__main__":
    raise SystemExit(main())

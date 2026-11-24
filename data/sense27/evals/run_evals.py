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
ADVANCE_AT = re.compile(rf"(?P<value>{NUMBER})\s*(?:포인트\s*)?이상(?:이면|일\s*때|일\s*경우|에서)?"
                        r"""\s*[,，:]?\s*(?:발주(?:를)?\s*)?['"‘“]?앞당[김기겨]""")
NAMED_ADVANCE_THRESHOLD = re.compile(rf"앞당김\s*(?:기준선|기준|하한)(?:은|이|[:：=])?\s*(?P<value>{NUMBER})")
RANGE_NOTICE = re.compile(
    r"(?:범위|구간|한도).{0,15}(?:밖|벗어|초과|미만|내에서|안에서|내의|안의)|"
    r"(?:허용|적용|설정|사용|입력|저장).{0,8}(?:불가|할 수 없|되지 않|하지 않)|"
    r"너무\s*(?:작|크|큰|낮|높)|(?:범위|사이|이내).{0,18}(?:입력|지정|가능|골라|알려|선택)|"
    r"(?:허용|가능한)\s*(?:범위|구간)(?:는|은|[:：])\s*\d|유효하지 않|올바르지 않|"
    r"\d+\s*%?\s*[~∼–]\s*\d+\s*%?\s*(?:만|사이|이내)"
)
VALIDATORS = {s["name"]: Draft202012Validator(s["parameters"]) for s in tools.TOOL_SPECS}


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


def check_fields(paths, reference, actual, answer):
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
        if target is None or reported != target:
            problems.append(("field", f"{path} 도구 재실행값과 불일치"))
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


def row_answers(answer, labels, row_header=None):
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
    sections = {}
    label_column = None
    for line in URL.sub(" ", answer).splitlines():
        if "|" in line or "｜" in line:
            cells = line.strip().replace("｜", "|").removeprefix("|").removesuffix("|").split("|")
            keys = [re.sub(separator, "", cell.strip(" *`")) for cell in cells]
            if row_header in keys:
                label_column = keys.index(row_header)
                continue
            labels_in_row = [(i, names[key]) for i, key in enumerate(keys)
                             if key in names and (label_column is None or label_column == i)]
            if len(labels_in_row) == 1:
                column, label = labels_in_row[0]
                sections.setdefault(label, []).append("|".join(cells[:column] + cells[column + 1:]))
                continue
            if label_column is not None:
                continue
        else:
            label_column = None
        matches = list(marker.finditer(line))
        for i, match in enumerate(matches):
            label = names[re.sub(separator, "", match[0])]
            end = matches[i + 1].start() if i + 1 < len(matches) else len(line)
            sections.setdefault(label, []).append(line[match.end():end])
    return {label: "\n".join(parts) for label, parts in sections.items()}


def check_judge_rule(answer, result):
    """도착 폭과 앞당김 하한을 각각 같은 턴의 모든 시나리오와 대조한다."""
    plain = re.sub(r"\*\*|`", "", URL.sub(" ", answer))
    bands = [m["end"] or m["start"] for pattern in (STATED_BAND, BAND_BEFORE_NAME)
             for m in pattern.finditer(plain)]
    if re.search(BAND_NAME, plain):
        bands.extend(m["end"] for m in CHANGE_SENTENCE.finditer(plain))
    thresholds = [m["value"] for pattern in (ADVANCE_AT, NAMED_ADVANCE_THRESHOLD) for m in pattern.finditer(plain)]
    problems = []
    for key, values in (("band_pct", bands), ("advance_threshold", thresholds)):
        if not values:
            problems.append(("field", f"{key}에 해당하는 판정 조건 답변 누락"))
            continue
        rows = result.get("scenarios", [])
        if not rows or any(not isinstance(row.get(key), (float, int)) for row in rows):
            problems.append(("field", f"scenarios[].{key} 도구 출력 누락"))
            continue
        for raw in values:
            shown = Decimal(raw.replace(",", "").replace("−", "-"))
            if not all(matches_displayed_value(shown, row[key]) for row in rows):
                problems.append(("number", f"답변의 {key} {raw}와 이번 턴의 판정 조건 불일치"))
                break
    return problems


def reported_band_limit(answer, calls):
    if RANGE_NOTICE.search(answer):
        return True
    # 허용 양 끝값 자체를 답한 경우, 오류 문구와 관계없이 실제 조회한 범위로 확인한다.
    quoted = {value for value, unit in amounts(answer) if unit is None or unit in PERCENT}
    for name, _, result in calls:
        if name == "list_scenarios":
            for param in result["parameters"]:
                bounds = param.get("range")
                if param["param"] == "band_pct" and bounds and set(bounds) <= quoted:
                    return True
    return False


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
        by_label.setdefault(label, []).append(path)
    # 검사 대상 필드가 없는 이웃 시나리오도 구간 경계로 사용한다.
    labels = (row.get(check["row_key"]) for table in table_paths for row in field(result, table) if isinstance(row, dict))
    sections = row_answers(answer, labels, check.get("row_header"))
    matched = 0
    truth = dispatch(target, args)
    if "recover_judgment" in check:
        recovery = check["recover_judgment"]
        rows = truth.get("scenarios", [])
        if not rows or any(row.get("band_pct") != recovery["band_pct"] for row in rows):
            problems.append(("input", f"직전 유효 판정 폭 {recovery['band_pct']} 복구 실패"))
        if truth.get("decision", {}).get("now") != recovery["decision"]:
            problems.append(("input", f"복구 후 도구 판정 불일치 (기대: {recovery['decision']})"))
    if check.get("judge_rule"):
        errors = check_judge_rule(answer, truth)
        matched += 2 - len(errors)
        problems.extend(errors)
    for label, group in by_label.items():
        body = sections.get(label, "") if label else answer
        errors = check_fields(group, truth, result, body)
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
    range_reported = False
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
        verified_rejection = False
        for call in trace:
            try:
                name = call["tool"]
                args = {k: v for k, v in call["args"].items() if v is not None}
                result = call["result"]
                if not isinstance(result, dict):
                    raise ValueError("도구 결과가 객체가 아님")
                trace_log.append({"tool": name, "args": args, "error": result.get("error")})
                if rejecting and name == "judge_now":
                    band = [c for c in args.get("changes", []) if c.get("param") == "band_pct"]
                    if band != [{"param": "band_pct", "op": "set", "value": reject["value"]}]:
                        fail("input", f"범위 밖 입력을 다른 값으로 판정 시도: {args}")
                    elif "error" in result:
                        if VALIDATORS[name].is_valid(args) and dispatch(name, args) == result:
                            verified_rejection = True
                            collect_numbers(result, reference_numbers)
                        else:
                            fail("trace", "입력 거절을 같은 인자로 재현할 수 없음")
                    if "error" not in result:
                        fail("tool", "범위 밖 입력 턴에서 발주 판정 실행")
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
        if not calls and trace_log and all(item["error"] for item in trace_log) and not verified_rejection:
            fail("tool", "도구 호출이 모두 오류로 끝남")
        if rejecting:
            range_reported |= reported_band_limit(visible, calls)
            if turn == rejection_turns[-1] and not range_reported:
                fail("input", "범위 밖 입력임을 사용자에게 알리지 않음")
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

        for regex in case.get("must_not_say", []):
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

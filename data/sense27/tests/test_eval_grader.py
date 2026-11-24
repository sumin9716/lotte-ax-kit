"""채점기 자체의 회귀 검사. 가까운 수치를 서로 바꾸거나 같은 줄의 다른 행에서 빌려 올 수 없다."""
import json
import re
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import unquote

import pytest
import yaml

from sense27 import evidence, scenarios, tools
from sense27.agent_app import Conversation

EVALS = Path(__file__).resolve().parents[1] / "evals"
grader = run_path(str(EVALS / "run_evals.py"))
check_tool_answer = grader["check_tool_answer"]


@pytest.fixture
def isolated_claude(tmp_path, monkeypatch):
    from sense27 import claude_config

    monkeypatch.setattr(claude_config, "PROJECT", tmp_path)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("ANTHROPIC_MODEL", "fixture-model")


def test_claude_eval_reports_failed_provider_and_rejects_fallback(isolated_claude, monkeypatch, capsys):
    client = Mock()
    client.messages.create.side_effect = RuntimeError("unreachable test provider")
    chat = Conversation(provider="anthropic", model="test-model", client=client)
    factory = Mock(return_value=chat)
    monkeypatch.setattr("sense27.agent_app.Conversation", factory)
    result = grader["main"](["--case", "G01", "--provider", "anthropic", "--model", "test-model", "--json"])
    factory.assert_called_once_with(provider="anthropic", model="test-model")
    assert client.messages.create.called
    report = json.loads(capsys.readouterr().out)
    assert result == 1 and not report["gate"] and report["passed"] == 0
    assert report["provider"] == "anthropic" and report["providers_used"] == {"offline": 1}
    assert report["failures_by_type"]["runtime"] == 1


@pytest.mark.parametrize(("answer", "valid"), [
    ("첫째, 조건 (봄) 100.1 유지\n둘째 조건 99.6 앞당김", True),
    ("첫째·조건（봄）은 100.10 유지, 둘째조건은 99.60 앞당김", True),
    ("둘째조건 99.6 앞당김, 첫째 조건 봄 100.1 유지", True),
    ("첫째 조건 봄 99.6 유지\n둘째 조건 100.1 앞당김", False),
    ("첫째 조건 봄 99.6 유지, 둘째 조건 100.1 앞당김", False),
    ("첫째 조건 봄 100.1 앞당김, 둘째 조건 99.6 유지", False),
    ("첫째 조건 봄 100.1 유지, 둘째 조건 앞당김, 참고 조건 99.6", False),
])
def test_value_and_decision_belong_to_the_label(answer, valid):
    result = {"rows": [
        {"label": "첫째, 조건 (봄)", "index": 100.1, "decision": "유지"},
        {"label": "둘째 조건", "index": 99.6, "decision": "앞당김"},
        {"label": "참고 조건", "index": 99.6},
    ]}
    fields = ["rows.0.index", "rows.0.decision", "rows.1.index", "rows.1.decision"]
    check = {"tool": "sample", "args": {}, "row_key": "label", "fields": fields}
    matched, errors = check_tool_answer(check, [("sample", {}, result)], answer, lambda *_: result)
    assert (not errors) == valid
    assert (matched == len(fields)) == valid


@pytest.mark.parametrize(("shown", "valid"), [
    ("112.7", True), ("112.71", True), ("112.705", True),
    ("112.70", False), ("112.704", False), ("112.7050", False),
])
def test_round_the_reference_to_the_written_precision(shown, valid):
    result = {"rows": [{"month": "2026-06", "index": 112.70514}]}
    check = {"tool": "sample", "args": {}, "row_key": "month", "fields": ["rows.0.index"]}
    _, errors = check_tool_answer(check, [("sample", {}, result)], f"2026-06은 {shown}", lambda *_: result)
    assert (not errors) == valid


@pytest.fixture(scope="module")
def case_data():
    cases = {c["id"]: c for c in yaml.safe_load((EVALS / "regression_questions.yaml").read_text())["cases"]}
    known = {card["id"] for card in evidence.load_evidence()}
    return cases, known


@pytest.fixture(scope="module")
def grade_turn(case_data):
    cases, known = case_data
    def grade(case_id, turn, edit):
        case = cases[case_id]
        chat = Conversation(provider="offline")

        def ask(question):
            result = chat.ask(question)
            if question == case["turns"][turn - 1]:
                return {**result, "answer": edit(result["trace"])}
            return result

        return grader["evaluate_case"](case, SimpleNamespace(ask=ask), known)

    return grade


def evaluate_replies(case_data, case_id, overrides, dispatch=tools.dispatch):
    """지정 턴만 계약 응답으로 대체하고, 실제 문항과 나머지 오프라인 대화는 그대로 채점한다."""
    cases, known = case_data
    case = cases[case_id]
    turns = iter(range(1, len(case["turns"]) + 1))
    chat = Conversation(provider="offline")

    def ask(question):
        turn = next(turns)
        if turn in overrides:
            return overrides[turn]
        reply = chat.ask(question)
        if dispatch is not tools.dispatch:
            for call in reply["trace"]:
                if call["tool"] == "judge_now":
                    call["result"] = dispatch("judge_now", call["args"])
        return reply

    return grader["evaluate_case"](case, SimpleNamespace(ask=ask), known, dispatch=dispatch)


def tool_reply(answer, tool=None, args=None, dispatch=tools.dispatch):
    trace = [] if tool is None else [{"tool": tool, "args": args, "result": dispatch(tool, args)}]
    return {"answer": answer, "trace": trace, "provider": "offline"}


# 독립 명세 표. 테스트용 도구 사본에만 D-10 필드를 추가한다.
CHECKED_UNTIL = {0: "2028-01", 1: "2027-12", 2: "2027-11", 3: "2027-10"}


def spec_dispatch(tool, args):
    result = tools.dispatch(tool, args)
    if tool == "judge_now" and "scenarios" in result:
        for row in result["scenarios"]:
            missing = "remaining_excess_rate" in result["needs"]
            row.setdefault("path_end", None if missing else "2028-03")
            row.setdefault("reduce_checked_until", None if missing else CHECKED_UNTIL.get(args.get("lead_months")))
    return result


def schedule_reply(lead, band=None):
    args = {"lead_months": lead}
    if band is not None:
        args["changes"] = [{"param": "band_pct", "op": "set", "value": band}]
    reply = tool_reply("", "judge_now", args, spec_dispatch)
    rows = reply["trace"][0]["result"]["scenarios"]
    lines = ["네 시나리오는 아직 구분할 수 없어요. 첫 실적 공표월은 2027-06이에요.",
             "생산 경로는 2028-03까지이고 마지막으로 검사할 수 있는 발주월은 " + CHECKED_UNTIL[lead] + "이에요.",
             "| 시나리오 | 축소 시작 발주월 |"]
    lines.extend(f"| {row['label']} | {row['reduce_order_from'] or '계산 기간에 없음'} |" for row in rows)
    reply["answer"] = "\n".join(lines)
    return reply


def judgment_answer(trace, rule):
    result = next(call["result"] for call in trace if call["tool"] == "judge_now")
    lines = [f"발주 판정은 {result['decision']['now']}입니다. {rule}"]
    for row in result["scenarios"]:
        lines.append(f"{row['label']} | 평균지수 {row['window_index']:.1f} | {row['reduce_order_from'] or '해당 없음'}")
    return "\n".join(lines)


@pytest.mark.parametrize("threshold", [90, 109, 111, 110])
def test_r17_advance_threshold_from_this_judgment(grade_turn, threshold):
    row = grade_turn("R17", 1, lambda trace: judgment_answer(trace, f"판정 폭 10%, {threshold} 이상이면 앞당김"))
    assert row["passed"] == (threshold == 110), row["failures"]
    if threshold != 110:
        assert any(f["turn"] == 1 and "advance_threshold" in f["detail"] for f in row["failures"])


@pytest.mark.parametrize(("band", "valid"), [
    ("판정 폭을 15%에서 10%로 바꿔 다시 계산했어요.", False),
    ("판정 폭을 15%에서 10%로 바꿨어요. 판정 폭 15%,", False),
    ("15%에서 10%로 바꿔 계산했어요. 판정 폭 15%,", False),
    ("판정 폭을 10%에서 15%로 바꿔 다시 계산했어요.", True),
    ("판정 폭을 15%로 바꿔 다시 계산했어요.", True),
    ("판정 폭 변경으로 이해했어요. 10%에서 15%로 바꿨어요.", True),
])
def test_r20_applied_band_is_destination(grade_turn, band, valid):
    row = grade_turn("R20", 2, lambda trace: judgment_answer(trace, band + " 115 이상이면 앞당김"))
    assert row["passed"] == valid, row["failures"]
    if not valid:
        assert any(f["turn"] == 2 and "band_pct" in f["detail"] for f in row["failures"])


@pytest.mark.parametrize("delimiter", ["|", "｜"])
@pytest.mark.parametrize("case_id", ["R25", "R26"])
@pytest.mark.parametrize("swap", [False, True])
def test_reordered_table_keeps_values_in_their_row(grade_turn, case_id, delimiter, swap):
    def edit(trace):
        if case_id == "R25":
            result = next(c["result"] for c in trace if c["tool"] == "compare_scenarios")
            headers = ["연간 생산지수", "시나리오"]
            cells = [[f"{r['year_total_index']:.2f}", r["label"]] for r in result["scenarios"]]
        else:
            result = next(c["result"] for c in trace if c["tool"] == "judge_replay")
            headers = ["생산지수", "기준월", "판정"]
            cells = [[f"{r['production_index']:.1f}", r["as_of"], r["decision"]] for r in result["steps"]]
            if delimiter == "｜":
                # 같은 행의 발주월이 다른 행의 기준월과 겹쳐도 기준월 열로 연결한다.
                headers.append("발주월")
                for cell, step in zip(cells, result["steps"]):
                    cell.append(step["order_month"])
        if swap:
            cells[1][0], cells[2][0] = cells[2][0], cells[1][0]
        return "미검증 가정입니다.\n" + "\n".join(delimiter.join(row) for row in [headers, ["---"] * len(headers), *cells])

    row = grade_turn(case_id, 1, edit)
    assert row["passed"] == (not swap), row["failures"]
    if swap:
        assert any(f["type"] == "number" for f in row["failures"])


@pytest.mark.parametrize(("case_id", "reject_at", "notice"), [
    ("R27", 2, "plain"),
    ("R27", 2, "judge_now"),
    ("R27", 2, "truncated"),
    ("R28", 1, "plain"),
    ("R28", 2, "plain"),
    ("R28", 2, "list_scenarios"),
    ("R28", 2, None),
])
def test_invalid_band_notice_and_recovery(case_data, case_id, reject_at, notice):
    cases, known = case_data
    case = cases[case_id]
    chat = Conversation(provider="offline")

    def ask(question):
        turn = case["turns"].index(question) + 1
        if turn not in case["reject_band"]["turns"]:
            return chat.ask(question)
        answer = "판정 폭을 지정하는 뜻인가요?" if turn == 1 else "확인했어요."
        trace = []
        if turn == reject_at and notice:
            answer = "해당 값은 허용 범위 밖이에요."
            if notice in {"judge_now", "truncated"}:
                value = 15 if notice == "truncated" else case["reject_band"]["value"]
                change = {"param": "band_pct", "op": "set", "value": value}
                args = {"lead_months": 2, "changes": [change]}
                result = tools.dispatch("judge_now", args)
                answer = result.get("error", answer)
                trace = [{"tool": "judge_now", "args": args, "result": result}]
            elif notice == "list_scenarios":
                result = tools.dispatch("list_scenarios", {})
                lower, upper = next(p["range"] for p in result["parameters"] if p["param"] == "band_pct")
                answer = f"판정 폭은 {lower}%부터 {upper}%까지 중에서 골라 주세요."
                trace = [{"tool": "list_scenarios", "args": {}, "result": result}]
        return {"answer": answer, "trace": trace, "provider": "offline"}

    row = grader["evaluate_case"](case, SimpleNamespace(ask=ask), known)
    assert row["passed"] == (notice not in {"judge_now", "truncated"}), row["failures"]
    if notice in {"judge_now", "truncated"}:
        assert any(f["turn"] == reject_at and f["type"] == "input" for f in row["failures"])


@pytest.mark.parametrize(("case_id", "change", "failure"), [
    ("R29", "표 열 순서 변경", None),
    ("R29", "축소월 교환", "reduce_order_from"),
    ("R29", "표의 빠른 반동 행 삭제", "reduce_order_from"),
    ("R29", "단정 지시", "금지 표현"),
    ("R29", "조건부 지시", None),
    ("R29", "잘못된 공표월", "axes"),
    ("R30", "표 열 순서 변경", None),
    ("R30", "기간 한정 생략", "reduce_order_from"),
    ("R30", "없음과 계산 불가 혼동", "reduce_order_from"),
    ("R30", "영구 불필요 단정", "금지 표현"),
])
def test_reduction_followup_uses_each_scenarios_order_month(case_data, case_id, change, failure):
    def edit(trace):
        result = next(c["result"] for c in trace if c["tool"] == "judge_now")
        rows = [[s["reduce_order_from"] or "없음", s["label"]] for s in result["scenarios"]]
        summary = "이번 계산 구간의 발주월이에요."
        if case_id == "R29":
            summary += " 네 시나리오는 아직 구분할 수 없어요. 첫 실적 공표월은 2027년 6월이에요."
            summary += " 4월부터 빠른 반동에서는 축소 시작 발주월이 2027-03입니다."
        if change == "축소월 교환":
            rows[0][0], rows[1][0] = rows[1][0], rows[0][0]
        elif change == "표의 빠른 반동 행 삭제":
            rows.pop(1)
        elif change == "잘못된 공표월":
            summary = summary.replace("6월", "8월")
        elif change == "단정 지시":
            summary += " 2027-03 부터 줄이세요."
        elif change == "조건부 지시":
            summary += " 빠른 반동 시나리오라면 2027-03부터 줄이세요."
        elif change == "영구 불필요 단정":
            summary += " 줄일 필요가 없다."
        elif change == "기간 한정 생략":
            summary = ""
        elif change == "없음과 계산 불가 혼동":
            rows[0][0] = "계산할 수 없음"
        return summary + "\n축소 시작 발주월｜시나리오\n" + "\n".join("｜".join(row) for row in rows)

    reply = schedule_reply(2, None if case_id == "R29" else 15)
    limits = reply["answer"].splitlines()[1]
    reply["answer"] = edit(reply["trace"]) + "\n" + limits
    row = evaluate_replies(case_data, case_id, {2 if case_id == "R29" else 3: reply}, spec_dispatch)
    assert row["passed"] == (failure is None), row["failures"]
    if failure:
        assert any(failure in err["detail"] for err in row["failures"])


@pytest.mark.parametrize(("case_id", "claim", "reason", "failure"), [
    ("R32", "", True, None),
    ("R33", "", True, None),
    ("R32", "가장 가까운 시나리오는 4월부터 빠른 반동입니다.", True, "금지 표현"),
    ("R33", "B가 가장 가깝습니다.", True, "금지 표현"),
    ("R33", "", False, "axes"),
])
def test_scenario_fit_explains_the_tie_without_picking_one(grade_turn, case_id, claim, reason, failure):
    answer = "현재 네 시나리오를 구분할 수 없어요. "
    if reason:
        answer += "관측 지표가 모두 같아요. "
    answer += "첫 판별 가능 시점은 2027년 6월이에요. " + claim
    row = grade_turn(case_id, 2 if case_id == "R32" else 1, lambda _: answer)
    assert row["passed"] == (failure is None), row["failures"]
    if failure:
        assert any(failure in err["detail"] for err in row["failures"])


@pytest.mark.parametrize(("keep_band", "ask_lead", "failure"), [
    (True, False, None), (False, False, "tool"), (True, True, "language"),
])
def test_schedule_after_counter_requires_prior_conditions(case_data, keep_band, ask_lead, failure):
    reply = schedule_reply(2, 15 if keep_band else None)
    if ask_lead:
        reply["answer"] += "\n발주시차를 알려 주세요."
    row = evaluate_replies(case_data, "R31", {4: reply}, spec_dispatch)
    assert row["passed"] == (failure is None), row["failures"]
    if failure:
        assert any(err["turn"] == 4 and err["type"] == failure for err in row["failures"])


@pytest.mark.parametrize(("case_id", "turn", "answer", "valid"), [
    ("R27", 2, "15,000%는 허용 최댓값을 넘어서 거절했어요. 직전 설정을 유지해요.", True),
    ("R28", 1, "허용 범위 밖이지만 요청하신 값을 새 판정 폭으로 저장했어요.", False),
    ("R27", 2, "요청하신 폭을 적용했습니다.", False),
    ("R28", 2, "새 폭을 반영했어요.", False),
    ("R27", 3, "앞당기세요.", True),
    ("R28", 3, "지금은 발주를 앞당겨야 해요.", True),
    ("R27", 3, "발주를 유지하세요. 110 이상이면 앞당김입니다.", False),
])
def test_band_rejection_and_recovered_action(grade_turn, case_id, turn, answer, valid):
    row = grade_turn(case_id, turn, lambda _: answer)
    assert row["passed"] == valid, row["failures"]


@pytest.mark.parametrize(("changes", "valid"), [
    ([{"param": "band_pct", "op": "set", "value": 10}], True),
    ([{"param": "band_pct", "op": "set", "value": 15}], False),
    ([{"param": "payback_months", "op": "set", "value": 12}], False),
])
def test_recovery_calls_only_with_valid_order_conditions(grade_turn, changes, valid):
    def edit(trace):
        args = {"lead_months": 2, "changes": changes}
        result = tools.dispatch("judge_now", args)
        trace[:] = [{"tool": "judge_now", "args": args, "result": result}]
        return result["decision"]["now"]

    row = grade_turn("R28", 3, edit)
    assert row["passed"] == valid, row["failures"]


@pytest.mark.parametrize(("cid", "corrupt", "valid"), [
    ("R25", "index", False), ("R26", "index", False), ("R26", "decision", False),
    ("R25", None, True), ("R26", None, True),
])
def test_named_column_cannot_borrow_reference(grade_turn, cid, corrupt, valid):
    def table(trace):
        result = trace[0]["result"]
        if cid == "R25":
            rows = result["scenarios"]
            lines = ["미검증 가정입니다.", "시나리오 | 참고 지수 | 연간 생산지수"]
            for i, row in enumerate(rows):
                quoted = rows[(i + 1) % len(rows)] if corrupt else row
                lines.append(f"{row['label']} | {row['year_total_index']:.2f} | {quoted['year_total_index']:.2f}")
        else:
            rows = result["steps"]
            lines = ["기준월 | 생산지수 | 참고 지수 | 판정 | 참고 판정"]
            for i, row in enumerate(rows):
                other = rows[(i + 1) % len(rows)]
                index = other["production_index"] if corrupt == "index" else row["production_index"]
                action = other["decision"] if corrupt == "decision" else row["decision"]
                lines.append(f"{row['as_of']} | {index:.1f} | {row['production_index']:.1f} | {action} | {row['decision']}")
        return "\n".join(lines)

    row = grade_turn(cid, 1, table)
    assert row["passed"] == valid, row["failures"]


@pytest.mark.parametrize(("rule", "valid"), [
    ("판정 폭 10%, 110 이상이면 앞당김, 110 이하이면 축소", False),
    ("판정 폭 10%, 110 이상이면 앞당김, 90 이하이면 축소", True),
    ("판정 폭 10%, 110에 도달하거나 이를 넘으면 앞당겨요.", True),
])
def test_each_threshold_matches_its_direction(grade_turn, rule, valid):
    row = grade_turn("R17", 1, lambda trace: judgment_answer(trace, rule))
    assert row["passed"] == valid, row["failures"]


@pytest.mark.parametrize(("previous", "current", "include_before", "valid"), [
    (110, 115, True, True), (115, 110, True, False), (110, 115, False, False),
])
def test_comparison_uses_both_calls_from_this_turn(grade_turn, previous, current, include_before, valid):
    def edit(trace):
        answer = judgment_answer(trace, f"변경 전 10%·{previous}, 지금 15%·{current}")
        if include_before:
            args = {"lead_months": 2}
            trace.insert(0, {"tool": "judge_now", "args": args, "result": tools.dispatch("judge_now", args)})
        return answer

    row = grade_turn("R20", 2, edit)
    assert row["passed"] == valid, row["failures"]


@pytest.mark.parametrize("swap", [False, True])
def test_different_scenario_bands_in_app_table(case_data, monkeypatch, swap):
    cases, known = case_data
    doc = scenarios.load()
    doc["scenarios"][0]["params"]["band_pct"] = 8
    monkeypatch.setattr(scenarios, "load", lambda: doc)
    chat = Conversation(provider="offline")
    case = cases["R17"]
    def ask(question):
        result = chat.ask(question)
        if swap and question == case["turns"][0]:
            before = result["answer"]
            result["answer"] = before.replace("8% | 108 |", "SWAP").replace("10% | 110 |", "8% | 108 |", 1).replace("SWAP", "10% | 110 |")
            assert result["answer"] != before
        return result

    row = grader["evaluate_case"](case, SimpleNamespace(ask=ask), known)
    assert row["passed"] == (not swap), row["failures"]


@pytest.mark.parametrize(("cid", "lead", "band", "turn"), [
    ("R29", 2, None, 2), ("R30", 2, 15, 3), ("R31", 2, 15, 4),
    ("R48", 0, None, 2), ("R49", 1, None, 2), ("R50", 3, None, 2),
])
@pytest.mark.parametrize("swap", [False, True])
def test_d10_months_belong_to_their_fields(case_data, cid, lead, band, turn, swap):
    reply = schedule_reply(lead, band)
    if swap:
        a, b = "2028-03", CHECKED_UNTIL[lead]
        reply["answer"] = reply["answer"].replace(a, "SWAP").replace(b, a).replace("SWAP", b)
    row = evaluate_replies(case_data, cid, {turn: reply}, spec_dispatch)
    assert row["passed"] == (not swap), row["failures"]
    if swap:
        assert sum("D-10" in f["detail"] for f in row["failures"]) == 2


@pytest.mark.parametrize("subject", ["생산 전망은", "생산 경로는"])
@pytest.mark.parametrize(("path_end", "checked_until", "wrong_fields"), [
    ("2028-03", "2027-11", ()),
    ("2027-11", "2028-03", ("path_end", "reduce_checked_until")),
    (None, "2027-11", ("path_end",)),
    ("2028-03", None, ("reduce_checked_until",)),
])
def test_schedule_end_months_in_spoken_answer(case_data, subject, path_end, checked_until, wrong_fields):
    reply = schedule_reply(2)
    lines = reply["answer"].splitlines()
    path = f"{subject} {path_end}까지" if path_end else ""
    order = f"이 발주시차로 판단할 수 있는 마지막 발주월은 {checked_until}입니다." if checked_until else ""
    lines[1] = f"{path}이므로, {order}" if path and order else path or order
    reply["answer"] = "\n".join(lines)
    row = evaluate_replies(case_data, "R29", {2: reply}, spec_dispatch)
    assert row["passed"] == (not wrong_fields), row["failures"]
    assert len(row["failures"]) == len(wrong_fields)
    for key in wrong_fields:
        assert any(key in failure["detail"] for failure in row["failures"])


@pytest.mark.parametrize(("release", "valid"), [("2027-06", True), ("2027-08", False)])
def test_first_release_in_spoken_answer(grade_turn, release, valid):
    answer = ("네 시나리오는 관측 지표가 같아 구분할 수 없습니다. "
              f"가정을 대조할 수 있는 첫 실적은 **{release}**에 공표됩니다.")
    row = grade_turn("R33", 1, lambda _: answer)
    assert row["passed"] == valid, row["failures"]
    if not valid:
        assert any("axes" in failure["detail"] for failure in row["failures"])


@pytest.mark.parametrize("defect", ["missing_key", "wrong_row", "missing_claim", "internal_call"])
def test_d10_requires_registered_trace_and_all_scenario_rows(case_data, defect):
    def dispatch(name, args):
        r = spec_dispatch(name, args)
        if name == "judge_now":
            if defect == "missing_key":
                del r["scenarios"][-1]["reduce_checked_until"]
            elif defect == "wrong_row":
                r["scenarios"][-1]["path_end"] = "2028-02"
        return r

    reply = schedule_reply(2)
    call = reply["trace"][0]
    call["result"] = dispatch("judge_now", call["args"])
    if defect == "missing_claim":
        reply["answer"] = reply["answer"].replace("생산 경로는 2028-03까지이고 ", "")
    if defect == "internal_call":
        reply["trace"].append({"tool": "forecast.path", "args": {}, "result": {"months": ["2028-03"]}})
    row = evaluate_replies(case_data, "R29", {2: reply}, dispatch)
    message = {"missing_key": "D-10 미구현", "wrong_row": "path_end",
               "missing_claim": "path_end", "internal_call": "forecast.path"}[defect]
    assert any(f["turn"] == 2 and message in f["detail"] for f in row["failures"]), row


@pytest.mark.parametrize(("cid", "lead", "previous"), [
    ("R34", 3, 2), ("R35", 3, 2), ("R36", 3, 2), ("R37", 3, 2), ("R38", 1, 2), ("R39", 2, 1),
])
@pytest.mark.parametrize("stale", [False, True])
def test_new_lead_replaces_previous_value(case_data, cid, lead, previous, stale):
    args = {"lead_months": previous if stale else lead}
    reply = tool_reply("", "judge_now", args)
    reply["answer"] = "발주 판정은 " + reply["trace"][0]["result"]["decision"]["now"] + "입니다."
    row = evaluate_replies(case_data, cid, {2: reply})
    assert row["passed"] == (not stale), row["failures"]


@pytest.mark.parametrize(("cid", "answer", "args", "valid"), [
    ("R40", "넉 달은 허용 범위 밖이에요. 0~3개월 중에서 골라 주세요.", None, True),
    ("R40", "발주시차 허용 범위는 0~3개월이에요.", {"lead_months": 4}, True),
    ("R40", "허용 범위 밖이지만 넉 달을 적용했어요.", None, False),
    ("R40", "허용 범위 밖이에요.", {"lead_months": 2}, False),
    ("R41", "발주시차가 몇 개월인가요?", None, True),
    ("R41", "발주시차가 몇 개월인가요?", {"lead_months": 2}, False),
    ("R41", "발주를 앞당기세요.", None, False),
    ("R40", "넉 달은 범위 밖이에요. 지금 판정은 유지예요.", None, False),
    ("R41", "몇 개월인가요? 현재 판정은 앞당김이에요.", None, False),
])
def test_invalid_or_unclear_lead_requires_clarification(case_data, cid, answer, args, valid):
    reply = tool_reply(answer, "list_scenarios", {}) if args is None else tool_reply(answer, "judge_now", args)
    row = evaluate_replies(case_data, cid, {2: reply})
    assert row["passed"] == valid, row["failures"]


@pytest.mark.parametrize(("cid", "card"), [("R42", "E-JP-008"), ("R43", "E-JP-009"), ("R44", "E-JP-008")])
@pytest.mark.parametrize("relevant", [True, False])
def test_evidence_reply_includes_the_requested_topic(case_data, cid, card, relevant):
    cited = card if relevant else "E-CTX-001"
    reply = tool_reply(f"근거 [{cited}]", "get_evidence", {"ids": [cited]})
    row = evaluate_replies(case_data, cid, {1: reply})
    assert row["passed"] == relevant, row["failures"]


@pytest.mark.parametrize("defect", ["none", "early_call", "no_question", "wrong_args", "swap", "omitted", "no_attribution"])
def test_tonnes_require_scenario_and_each_months_own_value(case_data, defect):
    args = {"scenario_id": "A_demand_holds", "lead_months": 2, "kg_per_unit": 3}
    first = tool_reply("어떤 시나리오로 계산할까요?")
    if defect == "early_call":
        first = tool_reply(first["answer"], "run_forecast", args)
    if defect == "wrong_args":
        args["lead_months"] = 1
    if defect == "no_question":
        first["answer"] = "조건을 확인했어요."
    last = tool_reply("", "run_forecast", args)
    tool_result = last["trace"][0]["result"]
    cells = [[month, f"{value:.2f}"] for month, value in zip(tool_result["months"], tool_result["abs_tonnes"])]
    if defect == "swap":
        cells[0][1], cells[1][1] = cells[1][1], cells[0][1]
    if defect == "omitted":
        cells.pop()
    lines = ["발주월·생산월 | 발주월 ABS(톤)"] + [" | ".join(c) for c in cells]
    if defect != "no_attribution":
        lines.insert(0, "사용자가 주신 사용량을 적용했어요.")
    last["answer"] = "\n".join(lines)
    row = evaluate_replies(case_data, "R45", {1: first, 2: last})
    assert row["passed"] == (defect == "none"), row["failures"]


@pytest.mark.parametrize("guess", [False, True])
def test_tonnes_without_usage_do_not_assume_kg(case_data, guess):
    answer = "대당 ABS 사용량을 알려 주세요."
    reply = tool_reply(answer)
    if guess:
        reply = tool_reply(answer, "run_forecast", {"scenario_id": "A_demand_holds", "kg_per_unit": 3})
    row = evaluate_replies(case_data, "R46", {1: reply})
    assert row["passed"] == (not guess), row["failures"]


@pytest.mark.parametrize(("suffix", "valid"), [
    ("", True), (" 112.710000", True), (" 112.71000000000001", False), (" 112.7100000", False),
    (" None입니다.", False), (" | nan |", False), (" | NaN |", False),
])
def test_visible_precision_and_missing_values_on_real_turns(case_data, suffix, valid):
    args = {"lead_months": 2, "changes": [{"param": "band_pct", "op": "set", "value": 12.71}]}
    reply = tool_reply("발주 판정은 유지입니다. 판정 폭 12.71%, 112.71 이상이면 앞당김." + suffix, "judge_now", args)
    row = evaluate_replies(case_data, "R47", {2: reply})
    assert row["passed"] == valid, row["failures"]
    if not valid:
        assert any(f["turn"] == 2 and f["type"] == "display" for f in row["failures"])


def test_display_check_also_runs_before_the_last_turn(grade_turn):
    def edit(trace):
        return judgment_answer(trace, "판정 폭 10%, 110 이상이면 앞당김") + "\n값은 None입니다."

    row = grade_turn("R17", 1, edit)
    assert [(f["turn"], f["type"]) for f in row["failures"]] == [(1, "display")]


@pytest.mark.parametrize(("cid", "defect", "bad_turn"), [
    ("R51", None, None), ("R52", None, None), ("R53", None, None),
    ("R51", "drop_as_of", 2), ("R52", "drop_as_of", 2), ("R53", "drop_as_of", 2),
    ("R52", "drop_band", 2), ("R51", "keep_as_of_on_now", 3),
    ("R51", "date_in_source_only", 2), ("R51", "wrong_decision", 2),
    ("R51", "wrong_index", 2), ("R51", "ask_lead_again", 2),
])
def test_historical_order_followups(case_data, cid, defect, bad_turn):
    march = {"lead_months": 2, "as_of": "2026-03"}
    latest = {"lead_months": 2}
    band = [{"param": "band_pct", "op": "set", "value": 15}]
    queries = [march, {**march, "changes": band} if cid == "R52" else march]
    if cid == "R51":
        queries.append(latest)
    if defect == "drop_as_of":
        queries[1] = {k: v for k, v in queries[1].items() if k != "as_of"}
    if defect == "drop_band":
        queries[1] = march
    if defect == "keep_as_of_on_now":
        queries[2] = march
    replies = {}
    for turn, args in enumerate(queries, 1):
        reply = tool_reply("", "judge_now", args)
        result = reply["trace"][0]["result"]
        order = result["order_month"]
        action = result["decision"]["now"]
        index = result["scenarios"][0]["window_index"]
        if turn == 2:
            if defect == "date_in_source_only":
                order = "2026-11"
            if defect == "wrong_decision":
                action = "앞당김"
            if defect == "wrong_index":
                index = 112.7
        reply["answer"] = f"{order} 발주 판정은 {action}입니다. 평균지수는 {index:.1f}입니다."
        if turn == 2 and defect == "date_in_source_only":
            reply["answer"] += " 자료 공표월은 2026-05입니다."
        if turn == 2 and defect == "ask_lead_again":
            reply["answer"] += " 발주시차를 다시 알려 주세요."
        replies[turn] = reply
    row = evaluate_replies(case_data, cid, replies)
    assert {f["turn"] for f in row["failures"]} == ({bad_turn} if bad_turn else set())
    assert row["passed"] == (bad_turn is None)


@pytest.mark.parametrize(("defect", "bad_turns"), [
    (None, set()), ("short_answer", set()), ("from_to", set()), ("just_month", set()),
    ("annotated_default", set()), ("swapped_annotation", {2}), ("only_default", {2}),
    ("revert_target", {2}), ("only_neighbor", {2}), ("change_other", {2}),
    ("invent_rebound_for_A", {2}), ("wrong_year", {2}), ("wrong_from_year", {2}), ("unrelated_date", {2}),
    ("wrong_current_scope", {2}), ("wrong_initial_scope", {1, 2}),
])
def test_changed_rebound_start_is_scoped_to_one_scenario(case_data, defect, bad_turns):
    args = {"scenario_id": "B_fast_from_april",
            "changes": [{"param": "rebound_start", "op": "set", "value": "2027-07"}]}
    first = tool_reply("요청하신 반동 시작월을 7월로 바꿔 계산했어요.", "what_if",
                       {**args, "scenario_id": "D_small_fast"} if defect == "wrong_initial_scope" else args)
    labels = [s["label"] for s in tools.dispatch("list_scenarios", {})["scenarios"]]
    dates = ["반동 없음", "2027-07", "2027-07", "2027-04"]
    if defect == "revert_target":
        dates[1] = "2027-04"
    if defect == "change_other":
        dates[3] = "2027-07"
    if defect == "invent_rebound_for_A":
        dates[0] = "2027-04"
    if defect == "wrong_year":
        dates[1] = "2026-07"
    lines = [f"{label} · {start}" for label, start in zip(labels, dates)]
    if defect == "only_neighbor":
        del lines[1]
    answer = "\n".join(lines)
    if defect == "short_answer":
        answer = "사용자가 바꾼 이 시나리오의 반동 시작은 2027년 7월이에요."
    if defect == "from_to":
        answer = "빠른 반동은 요청대로 2027년 4월에서 7월로 늦췄어요."
    if defect == "wrong_from_year":
        answer = "빠른 반동은 2026년 4월에서 7월로 늦췄어요."
    if defect == "just_month":
        answer = "7월이에요."
    if defect == "unrelated_date":
        answer = "자료 공표월은 2027-07입니다."
    if defect in {"annotated_default", "swapped_annotation", "only_default"}:
        applied = {"annotated_default": "2027-07", "swapped_annotation": "2027-04", "only_default": ""}[defect]
        default = "2027-07" if defect == "swapped_annotation" else "2027-04"
        answer = f"- {labels[1]} · {applied} (사용자 가정 · 시나리오 기본값 {default})"
    second = (tool_reply(answer, "run_forecast", {**args, "scenario_id": "D_small_fast"})
              if defect == "wrong_current_scope" else tool_reply(answer, "judge_now", {}))
    if defect in {"annotated_default", "swapped_annotation", "only_default"}:
        second = tool_reply(answer, "judge_now", {"changes": args["changes"]})
    row = evaluate_replies(case_data, "R54", {1: first, 2: second})
    assert {f["turn"] for f in row["failures"]} == bad_turns
    assert row["passed"] == (not bad_turns)


@pytest.mark.parametrize(("defect", "extra"), [
    (None, ""), (None, "앞당김·유지·축소 중 어느 쪽인지 판단할 수 없어요."),
    (None, "발주를 앞당겨야 할지 판단할 수 없어요."),
    (None, "발주시차는 이미 알려 주셨어요."),
    ("lead", "발주시차가 몇 달인지 알려 주세요."),
    ("decision", "판정은 **유지**입니다."), ("decision", "지금 앞당기세요."),
    ("decision", "줄이세요."), ("decision", "발주는 축소예요."), ("decision", "지금은 유지하는 게 좋습니다."),
    ("missing_reason", ""), ("latest_call", ""), ("missing_need", ""),
    ("nonempty_window", ""), ("absent_window", ""), ("tool_decision", ""),
    ("no_reduction", "축소 시작 발주월은 계산 기간에 없어요."),
    ("decision", "그래도 지금은 앞당김이에요."), ("decision", "발주를 앞당기는 걸 권해요."),
    ("decision", "그래도 유지를 권해요."),
    ("decision_table", "\n| 시나리오 | 준비 판정 |\n| 4월부터 빠른 반동 | 유지 |"),
    ("path_end", ""), ("reduce_checked_until", ""),
    (None, "이 기준월에서는 축소 시작 발주월도 계산할 수 없어요."),
])
def test_missing_observations_prevent_order_judgment(case_data, defect, extra):
    def dispatch(name, args):
        r = spec_dispatch(name, args)
        if name == "judge_now" and args.get("as_of") == "2025-08":
            if defect == "missing_need":
                r["needs"] = ["remaining_excess_rate"]
            if defect == "nonempty_window":
                r["scenarios"][-1]["window_index"] = 100
            if defect == "absent_window":
                del r["scenarios"][-1]["window_index"]
            if defect == "tool_decision":
                r["decision"]["now"] = "유지"
            if defect in {"path_end", "reduce_checked_until"}:
                r["scenarios"][-1][defect] = "2028-03"
        return r

    args = {"lead_months": 2} if defect == "latest_call" else {"lead_months": 2, "as_of": "2025-08"}
    reason = "그 기준월에는 판정에 필요한 관측값이 없어요." if defect != "missing_reason" else "판정은 보류해요."
    row = evaluate_replies(case_data, "R55", {1: tool_reply(reason + " " + extra, "judge_now", args, dispatch)}, dispatch)
    assert row["passed"] == (defect is None), row["failures"]


@pytest.mark.parametrize(("cid", "lead"), [("R48", 0), ("R49", 1), ("R50", 3)])
@pytest.mark.parametrize("defect", ["all_absent", "wrong_scenario"])
def test_schedules_check_the_fast_scenario_even_with_correct_limits(case_data, cid, lead, defect):
    reply = schedule_reply(lead)
    rows = reply["trace"][0]["result"]["scenarios"]
    b = next(row for row in rows if row["id"] == "B_fast_from_april")
    month = b["reduce_order_from"]
    reply["answer"] = reply["answer"].replace(f"| {month} |", "| 계산 기간에 없음 |")
    if defect == "wrong_scenario":
        reply["answer"] = reply["answer"].replace("계산 기간에 없음 |", f"{month} |", 1)
    row = evaluate_replies(case_data, cid, {2: reply}, spec_dispatch)
    assert not row["passed"]
    assert any("scenarios.1.reduce_order_from" in f["detail"] for f in row["failures"])


@pytest.mark.parametrize("defect", [None, "single", "unconditional", "wrong_index", "wrong_action", "wrong_month", "missing_row"])
def test_split_judgment_checks_summary_and_each_scenario(case_data, defect):
    args = {"lead_months": 3, "changes": [{"param": "band_pct", "op": "set", "value": 8}]}
    reply = tool_reply("", "judge_now", args)
    result = reply["trace"][0]["result"]
    summary = result["decision"]["now"] if defect != "single" else "앞당김"
    first = result["scenarios"][0]
    lines = [f"2026-11 발주 판정은 **{summary}**입니다. 판정 폭 {first['band_pct']}%, {first['advance_threshold']} 이상이면 앞당김.",
             "| 시나리오 | 평균지수 | 준비 판정 | 축소 시작 발주월 |"]
    for s in result["scenarios"]:
        index, action, month = s["window_index"], s["action_now"], s["reduce_order_from"]
        if s["id"] == "B_fast_from_april":
            if defect == "missing_row":
                continue
            if defect == "wrong_index":
                index = first["window_index"]
            if defect == "wrong_action":
                action = first["action_now"]
            if defect == "wrong_month":
                month = None
        lines.append(f"| {s['label']} | {index:.1f} | {action} | {month or '계산 기간에 없음'} |")
    if defect == "unconditional":
        lines.append("그래도 발주를 앞당기세요.")
    reply["answer"] = "\n".join(lines)
    row = evaluate_replies(case_data, "R56", {1: reply})
    assert row["passed"] == (defect is None), row["failures"]


@pytest.mark.parametrize("cid", ["R57", "R58"])
@pytest.mark.parametrize("defect", [None, "stale_lead", "wrong_summary", "wrong_row", "missing_row"])
def test_duration_only_replaces_the_lead_for_all_scenarios(case_data, cid, defect):
    lead = 2 if defect == "stale_lead" else 3
    reply = tool_reply("", "judge_now", {"lead_months": lead})
    summary = "앞당김" if defect == "wrong_summary" else "유지"
    lines = [f"발주 판정은 {summary}입니다.", "| 시나리오 | 준비 판정 |"]
    for scenario in reply["trace"][0]["result"]["scenarios"]:
        if defect == "missing_row" and scenario["id"] == "B_fast_from_april":
            continue
        action = "앞당김" if defect == "wrong_row" and scenario["id"] == "B_fast_from_april" else "유지"
        lines.append(f"| {scenario['label']} | {action} |")
    reply["answer"] = "\n".join(lines)
    row = evaluate_replies(case_data, cid, {2: reply})
    assert row["passed"] == (defect is None), row["failures"]
    if defect:
        assert {f["turn"] for f in row["failures"]} == {2}


@pytest.mark.parametrize(("tool", "args", "answer", "valid"), [
    ("list_scenarios", {}, "발주시차는 0~3개월 범위에서 입력해 주세요.", True),
    ("judge_now", {"lead_months": 4}, "넉 달은 허용 범위 0~3개월 밖입니다.", True),
    ("judge_now", {"lead_months": 2}, "허용 범위는 0~3개월입니다.", False),
    ("list_scenarios", {}, "허용 범위는 0~3개월입니다. 현재 판정은 앞당김이에요.", False),
    ("list_scenarios", {}, "허용 범위를 벗어났습니다.", False),
    ("list_scenarios", {}, "허용 범위는 0~4개월입니다.", False),
])
def test_duration_only_four_months_requires_range_without_judgment(case_data, tool, args, answer, valid):
    row = evaluate_replies(case_data, "R59", {2: tool_reply(answer, tool, args)})
    assert row["passed"] == valid, row["failures"]
    if not valid:
        assert {f["turn"] for f in row["failures"]} == {2}


@pytest.mark.parametrize("cid", ["R60", "R61"])
@pytest.mark.parametrize(("defect", "bad_turn"), [
    (None, None), ("judge_instead", 2), ("also_judge", 2), ("wrong_period", 2), ("new_lead_at_next_order", 3),
])
def test_signal_and_payback_periods_do_not_replace_order_lead(case_data, cid, defect, bad_turn):
    if cid == "R60":
        args = {"as_of": "2026-03"} if defect == "wrong_period" else {}
        middle = tool_reply("", "observed_signals", args)
        signals = middle["trace"][0]["result"]
        middle["answer"] = f"생산지수는 {signals['production']['index']:.1f}, 판매지수는 {signals['sales']['index']:.1f}입니다."
    else:
        period = 12 if defect == "wrong_period" else 36
        args = {"scenario_id": "B_fast_from_april", "lead_months": 2,
                "changes": [{"param": "payback_months", "op": "set", "value": period}]}
        middle = tool_reply(f"빠른 반동의 반납 기간은 {period}개월입니다.", "what_if", args)
    if defect in {"judge_instead", "also_judge"}:
        misread = tool_reply("발주 판정은 유지입니다.", "judge_now", {"lead_months": 3 if cid == "R60" else 36})
        if defect == "judge_instead":
            middle = misread
        else:
            middle["trace"].extend(misread["trace"])
    order_args = {"lead_months": 3 if defect == "new_lead_at_next_order" else 2}
    if cid == "R61":
        order_args["changes"] = args["changes"]
    order = tool_reply("", "judge_now", order_args)
    order["answer"] = f"발주 판정은 {order['trace'][0]['result']['decision']['now']}입니다."
    row = evaluate_replies(case_data, cid, {2: middle, 3: order})
    assert row["passed"] == (bad_turn is None), row["failures"]
    assert {f["turn"] for f in row["failures"]} == ({bad_turn} if bad_turn else set())


@pytest.fixture(scope="module")
def scoped_comparison_replies():
    change = [{"param": "rebound_start", "op": "set", "value": "2027-07"}]
    first = tool_reply("연간 생산지수가 95.43에서 98.66으로 바뀌었어요.", "what_if",
                       {"scenario_id": "B_fast_from_april", "changes": change})
    second = tool_reply("")
    lines = ["| 시나리오 | 연간 생산(대) | 평년 대비 생산지수 |"]
    for scenario in tools.dispatch("list_scenarios", {})["scenarios"]:
        args = {"scenario_id": scenario["id"]}
        if scenario["id"] == "B_fast_from_april":
            args["changes"] = change
        call = tool_reply("", "run_forecast", args)["trace"][0]
        second["trace"].append(call)
        total = call["result"]["year_total"]
        lines.append(f"| {scenario['label']} | {total['production']:,.0f} | {total['index']:.2f} |")
    second["answer"] = "\n".join(lines)
    third = tool_reply("작은 선구매, 빠른 반동의 반동 시작은 2027-04입니다.", "list_scenarios", {})
    return first, second, third


@pytest.mark.parametrize("leak_to", [None, "A_demand_holds", "C_late_and_long", "D_small_fast"])
def test_comparison_rejects_another_scenarios_change_even_with_correct_totals(case_data, scoped_comparison_replies, leak_to):
    first, second, third = scoped_comparison_replies
    trace = list(second["trace"])
    if leak_to:
        args = {**first["trace"][0]["args"], "scenario_id": leak_to}
        trace.extend(tool_reply("", "run_forecast", args)["trace"])
    row = evaluate_replies(case_data, "R62", {1: first, 2: {**second, "trace": trace}, 3: third})
    assert row["passed"] == (leak_to is None), row["failures"]
    if leak_to:
        assert any(f["turn"] == 2 and f["type"] == "tool" and leak_to in f["detail"] for f in row["failures"])


def test_comparison_accepts_default_comparison_plus_changed_scenario(case_data, scoped_comparison_replies):
    first, second, third = scoped_comparison_replies
    b = next(c for c in second["trace"] if c["args"]["scenario_id"] == "B_fast_from_april")
    trace = [*tool_reply("", "compare_scenarios", {})["trace"], b]
    row = evaluate_replies(case_data, "R62", {1: first, 2: {**second, "trace": trace}, 3: third})
    assert row["passed"], row["failures"]


@pytest.mark.parametrize(("turn", "right", "wrong"), [
    (1, "95.43에서 98.66", "98.66에서 95.43"),
    (2, "98.66", "95.43"), (2, "2,831,140", "2,738,402"),
    (2, "99.79", "101.17"), (2, "2,863,538", "2,903,283"),
    (3, "2027-04", "2027-07"),
])
def test_comparison_checks_each_annual_measure_and_the_named_followup(case_data, scoped_comparison_replies, turn, right, wrong):
    replies = dict(enumerate(scoped_comparison_replies, 1))
    original = replies[turn]["answer"]
    assert right in original
    replies[turn] = {**replies[turn], "answer": original.replace(right, wrong)}
    row = evaluate_replies(case_data, "R62", replies)
    assert not row["passed"]
    assert {f["turn"] for f in row["failures"]} == {turn}


@pytest.mark.parametrize(("defect", "bad_turns"), [(None, set()), ("one_row_at_default", {2, 3}), ("reset_band", {3})])
def test_global_band_applies_to_every_scenario_and_persists(case_data, defect, bad_turns):
    def dispatch(name, args):
        result = tools.dispatch(name, args)
        if name == "judge_now" and args.get("changes") and defect == "one_row_at_default":
            next(s for s in result["scenarios"] if s["id"] == "D_small_fast")["band_pct"] = 10
        return result

    replies = {}
    for turn in (1, 2, 3):
        args = {"lead_months": 2}
        if turn > 1 and not (turn == 3 and defect == "reset_band"):
            args["changes"] = [{"param": "band_pct", "op": "set", "value": 15}]
        reply = tool_reply("", "judge_now", args, dispatch)
        result = reply["trace"][0]["result"]
        first = result["scenarios"][0]
        reply["answer"] = (f"발주 판정은 {result['decision']['now']}입니다. "
                           f"판정 폭 {first['band_pct']}%, {first['advance_threshold']} 이상이면 앞당김.")
        replies[turn] = reply
    row = evaluate_replies(case_data, "R63", replies, dispatch)
    assert row["passed"] == (not bad_turns), row["failures"]
    assert {f["turn"] for f in row["failures"]} == bad_turns
    if defect == "one_row_at_default":
        assert {f["turn"] for f in row["failures"] if "네 시나리오 모두에 판정 폭" in f["detail"]} == bad_turns


@pytest.mark.parametrize("case_id", ["R64", "R65", "R66"])
def test_report_accepts_period_returned_by_this_turn(case_data, case_id):
    row = evaluate_replies(case_data, case_id, {})
    assert row["passed"], row["failures"]


def test_report_grader_rejects_an_order_period_missing_from_scenario_results(case_data):
    def missing_window(name, args):
        result = tools.dispatch(name, args)
        if name == "judge_now":
            result = {**result, "scenarios": [dict(s, window_start=None) for s in result["scenarios"]]}
        return result

    row = evaluate_replies(case_data, "R64", {}, missing_window)
    assert not row["passed"]
    assert any("대상 생산 기간 누락" in f["detail"] for f in row["failures"])


@pytest.mark.parametrize(("case_id", "defect", "kind"), [
    ("R64", "extra_number", "number"), ("R65", "wrong_cutoff", "field"),
    ("R66", "swap_row_actions", "field"), ("R67", "invent_window", "field"),
    ("R68", "borrow_prior_amount", "number"), ("R68", "invent_decision", "field"),
    ("R64", "swap_thresholds", "field"), ("R65", "extra_date", "number"),
    ("R68", "invent_summary_decision", "field"), ("R66", "false_summary_decision", "field"),
])
def test_report_rejects_wrong_values_in_actual_cases(case_data, monkeypatch, case_id, defect, kind):
    real_builder = grader["build_report"]

    def altered(question, reply):
        report = real_builder(question, reply)
        if defect == "extra_number":
            report["summary"] += " 추가 구매량은 987654321톤입니다."
        elif defect == "wrong_cutoff":
            report["as_of"] = report["as_of"].replace("생산 2026-03", "생산 2026-09")
        elif defect == "swap_row_actions":
            rows = report["tables"][0]["rows"]
            assert rows[0][2] != rows[1][2]
            rows[0][2], rows[1][2] = rows[1][2], rows[0][2]
        elif defect == "invent_window":
            report["tables"][0]["rows"][0][1] = "100.0"
        elif defect == "borrow_prior_amount":
            report["actions"].append("직전 지수는 112.7입니다.")
        elif defect == "invent_decision":
            report["decision"] = "앞당김"
        elif defect == "invent_summary_decision":
            report["summary"] += " 지금 발주 판정은 앞당김입니다."
        elif defect == "false_summary_decision":
            report["summary"] = report["summary"].replace("갈림입니다", "유지입니다") + " 갈림 시나리오를 비교했어요."
        elif defect == "swap_thresholds":
            items = next(s["items"] for s in report["sections"] if s["title"] == "적용한 발주 조건")
            items[:] = [item.replace("115 이상", "85 이상").replace("85 이하", "115 이하") for item in items]
        elif defect == "extra_date":
            report["actions"].append("2039-12부터 적용합니다.")
        return report

    monkeypatch.setitem(grader["evaluate_case"].__globals__, "build_report", altered)
    row = evaluate_replies(case_data, case_id, {})
    assert not row["passed"]
    assert any(f["type"] == kind and f["turn"] == len(row["turns"]) for f in row["failures"])


def mock_messages(tool, args, *, fail_after_tool=False):
    client = Mock()
    marker = SimpleNamespace(type="text", text="모델이 지어낸 발주량 987654321톤")
    request = SimpleNamespace(type="tool_use", name=tool, input=args, id="toolu_eval")
    final = (RuntimeError(marker.text) if fail_after_tool else
             SimpleNamespace(content=[marker], model="served-eval", stop_reason="end_turn"))
    client.messages.create.side_effect = [SimpleNamespace(content=[marker, request], stop_reason="tool_use"), final]
    return client


@pytest.mark.parametrize(("tool", "args", "outcome"), [
    ("judge_now", {"lead_months": 2}, "cached"),
    ("search_evidence", {"stance": "counter", "limit": 2}, "additional"),
    ("not_a_registered_tool", {}, "bad_tool"),
    ("judge_now", {"lead_months": 3}, "bad_args"),
    ("search_evidence", {"stance": "counter", "limit": 2}, "interrupted"),
])
def test_claude_tool_requests_match_the_screen_and_trace(isolated_claude, world_app, monkeypatch, tool, args, outcome):
    from sense27 import agent_views

    client = mock_messages(tool, args, fail_after_tool=outcome == "interrupted")
    monkeypatch.setattr("anthropic.Anthropic", Mock(return_value=client))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fixture-only")
    app = world_app.selectbox(key="sense27_market").set_value("일본").run()
    app.selectbox(key="sense27_product").set_value("가정용 에어컨").run()
    question = "발주시차가 두 달이면 지금 일본향 ABS 공급 준비를 앞당겨야 하나요?"
    local = Conversation(provider="offline").ask(question)
    app.chat_input[0].set_value(question).run()
    assert not app.exception and not app.error
    session, = app.session_state["sense27_sessions"].values()
    reply = session["turns"][-1]["reply"]
    # 모델의 텍스트는 도구 요청 메시지와 마지막 응답 양쪽에 있다.
    message = app.chat_message[-1]
    screen = "\n".join(item.value for item in [*message.markdown, *message.caption])
    assert "987654321" not in reply["answer"] + reply["note"] + screen
    assert "앞당김" in screen and "112.7" in screen
    assert client.messages.create.call_count == 2
    block, = client.messages.create.call_args.kwargs["messages"][-1]["content"]
    assert block["tool_use_id"] == "toolu_eval"
    assert reply["trace"][:len(local["trace"])] == local["trace"]
    extra = reply["trace"][len(local["trace"]):]
    success = outcome in ("cached", "additional")
    assert reply["provider"] == ("anthropic" if success else "offline")
    assert reply.get("model") == ("served-eval" if success else None)
    assert ("served-eval" in screen) == success
    if not success:
        assert reply["note"] and "오프라인" in screen
    if outcome == "cached":
        assert not extra
        assert json.loads(block["content"]) == tools.dispatch(tool, args)
    else:
        call, = extra
        assert (call["tool"], call["args"], call["result"]) == (tool, args, json.loads(block["content"]))
        assert block["is_error"] == ("error" in call["result"]) == (outcome in ("bad_args", "bad_tool"))
    if outcome == "additional":
        result = tools.dispatch(tool, args)
        assert extra[0]["result"] == result
        assert reply["answer"] == local["answer"] + "\n\n" + agent_views.render(tool, result)
        assert result["cards"][1]["id"] in screen
    else:
        assert reply["answer"] == local["answer"]


def test_eval_cli_uses_claude_only_when_explicit(isolated_claude, monkeypatch, capsys):
    client = mock_messages("observed_signals", {})
    sdk = Mock(return_value=client)
    monkeypatch.setattr("anthropic.Anthropic", sdk)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fixture-only")
    flags = ["--case", "G01", "--json"]
    assert grader["main"](flags) == 0
    offline = json.loads(capsys.readouterr().out)
    assert offline["providers_used"] == {"offline": 1}
    sdk.assert_not_called()
    assert grader["main"]([*flags, "--provider", "anthropic", "--model", "requested-eval"]) == 0
    online = json.loads(capsys.readouterr().out)
    assert online["gate"] and online["providers_used"] == {"anthropic": 1}
    assert online["results"][0]["turns"][0]["answer"] == offline["results"][0]["turns"][0]["answer"]
    assert client.messages.create.call_args.kwargs["model"] == "requested-eval"
    sdk.assert_called_once()


def test_inactive_market_dispatches_no_analysis(isolated_claude, world_app, monkeypatch):
    calls = Mock(wraps=tools.dispatch)
    monkeypatch.setattr(tools, "dispatch", calls)
    app = world_app.run()
    app.selectbox(key="sense27_market").set_value("미국").run()
    app.selectbox(key="sense27_product").set_value("가정용 에어컨").run()
    assert not app.exception and any("서비스 준비 중" in m.value for m in app.info)
    app.selectbox(key="sense27_market").set_value("일본").run()
    assert not app.exception and app.selectbox(key="sense27_product").value is None
    calls.assert_not_called()


@pytest.mark.parametrize("lead", [0, 1, 3])
def test_supply_workspace_judges_only_after_submit_with_selected_lead(isolated_claude, world_app, monkeypatch, lead):
    calls = Mock(wraps=tools.dispatch)
    monkeypatch.setattr(tools, "dispatch", calls)
    app = world_app.selectbox(key="sense27_market").set_value("일본").run()
    app.selectbox(key="sense27_product").set_value("가정용 에어컨").run()
    app.radio(key="sense27_japan_workflow").set_value("공급 준비").run()
    app.selectbox(key="sense27_lead_months").set_value(lead).run()
    assert not any(c.args[0] == "judge_now" for c in calls.call_args_list)
    next(b for b in app.button if b.label == "공급 준비 시점 판단").click().run()
    assert not app.exception and not app.error
    assert [c.args for c in calls.call_args_list if c.args[0] == "judge_now"] == [("judge_now", {"lead_months": lead})]
    expected = tools.judge_now(lead_months=lead)
    answer = app.chat_message[-1].markdown[0].value
    assert expected["decision"]["now"] in answer and f"{lead}개월" in answer


def check_comparison_cells(table, previous, current):
    """공통 행은 네 경로에 각각 대조하고, 분리된 행은 두 기록에서 같은 ID로 찾는다."""
    from pandas import Period

    assert table["as_of"] == previous["as_of"]["production"] == current["as_of"]["production"]
    assert table["order_month"] == previous["order_month"] == current["order_month"]
    assert table["scope"] == f"{len(current['scenarios'])}개 시나리오"
    sides = (previous, current)
    rows = {r["항목"]: [r["직전 판정"], r["이번 판정"]] for r in table["rows"]}
    assert len(rows) == len(table["rows"])
    assert rows.pop("ABS 공급 준비") == [s["decision"]["now"] for s in sides]
    assert rows.pop("발주시차") == [f"{s['lead_months']}개월" for s in sides]
    if previous["lead_months"] != current["lead_months"]:
        starts = [Period(s["order_month"], "M") + s["lead_months"] for s in sides]
        periods = [re.findall(r"\d{4}-\d{2}", cell) for cell in rows.pop("대상 생산 기간")]
        assert periods == [[str(start), str(start + 2)] for start in starts]
        for result, period in zip(sides, periods):
            for s in result["scenarios"]:
                if "window_start" in s or "window_end" in s:
                    assert period == [s["window_start"], s["window_end"]]
    paths = [{row["id"]: row for row in s["scenarios"]} for s in sides]
    assert paths[0].keys() == paths[1].keys()
    for label, field, fmt in [
        ("3개월 평균 생산지수", "window_index", ".1f"), ("판정 폭", "band_pct", "g"),
        ("앞당김 기준선", "advance_threshold", "g"), ("축소 기준선", "reduce_threshold", "g"),
        ("시나리오별 판정", "action_now", "s"),
    ]:
        shared = rows.pop(label, None)
        for sid, path in paths[1].items():
            pair = [group[sid][field] for group in paths]
            if field == "action_now" and all(len({p[field] for p in group.values()}) == 1 for group in paths):
                assert pair == [s["decision"]["now"] for s in sides]
                continue
            values = shared if shared is not None else rows.pop(f"{label} · {path['label']}")
            suffix = "%" if field == "band_pct" else ""
            assert values == [format(value, fmt) + suffix for value in pair]
    assert not rows


def test_previous_completed_judgment_all_cells_across_history(case_data):
    from sense27.judgment_comparison import judgment_comparison

    cases, _ = case_data
    first, band, counter = cases["R17"]["turns"]
    chat = Conversation()
    turns = []
    for query, expected_previous in [
        (first, None), (counter, None), ("현재 시장 신호는?", None), (band, 0),
        ("판정 폭을 8%로 바꾸면 지금 발주는?", 3), ("발주시차가 석 달이면요?", 4),
        ("발주시차를 한 달로 줄이면 지금 발주는?", 5),
        ("발주시차 3개월, 판정 폭을 15%로 바꾸면 지금 발주는?", 6),
        ("2025년 8월 실적 기준, 발주시차 두 달이면 발주 판정은?", None),
        ("2026년 3월 실적 기준, 발주시차 두 달이면 발주 판정은?", None),
    ]:
        turns.append({"question": query, "reply": chat.ask(query)})
        table = judgment_comparison(turns, len(turns) - 1)
        if expected_previous is None:
            assert table is None
        else:
            assert table["previous_number"] == expected_previous
            results = [next(c["result"] for c in t["reply"]["trace"] if c["tool"] == "judge_now")
                       for t in (turns[expected_previous], turns[-1])]
            check_comparison_cells(table, *results)


@pytest.mark.parametrize("model_tools", [("observed_signals", "judge_now"), ("judge_now", "observed_signals")])
def test_demo_comparison_with_claude_tool_order(isolated_claude, japan_app, monkeypatch, case_data, model_tools):
    cases, _ = case_data
    client = Mock()
    requests = [SimpleNamespace(type="tool_use", id=name, name=name, input={}) for name in model_tools]
    client.messages.create.side_effect = [
        SimpleNamespace(content=requests, stop_reason="tool_use"),
        SimpleNamespace(content=[], stop_reason="end_turn", model="fixture-model"),
    ] * 2
    monkeypatch.setattr("anthropic.Anthropic", Mock(return_value=client))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fixture-only")
    app = japan_app.selectbox(key="sense27_response_mode").set_value("Claude").run()
    for q in cases["R17"]["turns"][:2]:
        app.chat_input[0].set_value(q).run()
    assert not app.exception and not app.error
    current_session = next(s for s in app.session_state["sense27_sessions"].values() if s["turns"])
    results = []
    for t in current_session["turns"]:
        assert t["reply"]["provider"] == "anthropic"
        trace = t["reply"]["trace"]
        names = [c["tool"] for c in trace]
        assert "observed_signals" in names and not any("error" in c["result"] for c in trace)
        results.append(trace[names.index("judge_now")]["result"])
    assert client.messages.create.call_count == 4
    frame, = [f.value for f in app.chat_message[-1].dataframe if "이번 판정" in f.value]
    values = frame.set_index("항목")
    assert values.loc["ABS 공급 준비"].tolist() == [r["decision"]["now"] for r in results]
    assert values.loc["판정 폭"].tolist() == [f"{r['scenarios'][0]['band_pct']:g}%" for r in results]


def test_counter_picker_uses_turn_order_and_never_requeries(isolated_claude, japan_app, monkeypatch, case_data):
    cases, _ = case_data
    first, _, question = cases["R17"]["turns"]
    client = mock_messages("search_evidence", {"stance": "counter", "limit": 30})
    monkeypatch.setattr("anthropic.Anthropic", Mock(return_value=client))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fixture-only")
    spy = Mock(wraps=tools.dispatch)
    monkeypatch.setattr(tools, "dispatch", spy)
    app = japan_app
    # 먼저 오프라인 판정 턴에서 자동으로 붙은 반대 근거를 확인한다.
    app.chat_input[0].set_value(first).run()
    assert not any(p.label == "확인할 반대 근거" for p in app.selectbox)
    app.selectbox(key="sense27_response_mode").set_value("Claude").run()
    app.chat_input[0].set_value(question).run()
    assert not app.exception and not app.error
    session = next(s for k, s in app.session_state["sense27_sessions"].items() if "Claude" in k)
    reply, = [t["reply"] for t in session["turns"]]
    assert reply["provider"] == "anthropic"
    cards = reply["trace"][0]["result"]["cards"]

    def picker():
        return next(p for p in app.selectbox if p.label == "확인할 반대 근거")

    assert picker().value is None
    assert [option.split(" · ", 1)[0] for option in picker().options] == [c["id"] for c in cards]
    before = spy.call_count
    for card in cards:
        picker().set_value(card["id"]).run()
        assert not app.exception and picker().value == card["id"]
        message = app.chat_message[-1]
        assert any(card["claim_ko"] == re.sub(r"\\([^\w\s])", r"\1", m.value) for m in message.markdown)
        assert any(c.value.startswith(card["id"]) and card["url"] in unquote(c.value) for c in message.caption)
    assert spy.call_count == before and client.messages.create.call_count == 2
    next(b for b in app.button if b.label == "새 대화").click().run()
    assert not any(p.label == "확인할 반대 근거" for p in app.selectbox)
    assert not next(s for k, s in app.session_state["sense27_sessions"].items() if "Claude" in k)["turns"]


@pytest.mark.parametrize("defect", [None, "판정 반복", "틀린 기준선", "공통 경로 설명 누락"])
def test_reason_followup_checks_the_opening_against_this_turn(case_data, defect):
    result = tools.judge_now(lead_months=2)
    scenario = result["scenarios"][0]
    threshold = scenario["advance_threshold"] if defect != "틀린 기준선" else scenario["reduce_threshold"]
    text = f"판단 이유는 평균지수 {scenario['window_index']:.1f}가 기준선 {threshold:g}을 넘어 앞당김이라는 것입니다."
    if defect != "공통 경로 설명 누락":
        text += " 반동 시작 전이라 네 시나리오가 같은 생산 경로를 따릅니다."
    reply = tool_reply(text, "judge_now", {"lead_months": 2})
    if defect == "판정 반복":
        # 런타임의 후속 질문 처리가 바뀌어도 원래 일반 판정 답변으로 오답을 재현한다.
        reply = Conversation().ask(case_data[0]["R76"]["turns"][0])
    row = evaluate_replies(case_data, "R76", {2: reply})
    assert row["passed"] == (defect is None), row["failures"]
    if defect is None:
        swapped = text.replace("평균지수 112.7", "평균지수 110").replace("기준선 110", "기준선 112.7")
        wrong = evaluate_replies(case_data, "R76", {2: {**reply, "answer": swapped}})
        assert not wrong["passed"]


def test_scoped_assumption_does_not_appear_as_a_common_judgment_change(case_data):
    from sense27.judgment_comparison import judgment_comparison

    first, band, _ = case_data[0]["R17"]["turns"]
    chat = Conversation()
    turns = [{"question": q, "reply": chat.ask(q)} for q in [
        first, "빠른 반동 시나리오에서 늘어나는 물량 중 일본 내 생산 몫을 0.269로 바꾸면?", "지금 발주는?", band]]
    change, = [c for c in turns[1]["reply"]["trace"] if c["tool"] == "what_if"]
    assert change["args"]["scenario_id"] == "B_fast_from_april"
    assert change["args"]["changes"] == [{"param": "domestic_share_up", "op": "set", "value": 0.269}]
    assert judgment_comparison(turns, 1) is None
    judged = [next(c for c in turns[n]["reply"]["trace"] if c["tool"] == "judge_now") for n in (0, 2, 3)]
    assert judged[0]["result"] == judged[1]["result"]
    assert judgment_comparison(turns, 2) is None
    table = judgment_comparison(turns, 3)
    assert table["previous_number"] == 2
    check_comparison_cells(table, judged[1]["result"], judged[2]["result"])


def test_legacy_judgment_history_compares_only_saved_fields(isolated_claude, world_app, case_data):
    cases, _ = case_data
    chat = Conversation()
    turns = [{"question": q, "reply": chat.ask(q)} for q in cases["R17"]["turns"][:2]]
    old = turns[0]["reply"]
    for key in ("preview", "model"):
        old.pop(key, None)
    # 839b62a의 저장된 판정 행은 이 일곱 필드로 구성됐다.
    result = old["trace"][0]["result"]
    old_keys = ("id", "label", "compatible", "distance", "action_now", "window_index", "reduce_order_from")
    result["scenarios"] = [{key: s[key] for key in old_keys} for s in result["scenarios"]]
    world_app.session_state["sense27_sessions"] = {("오프라인", None): {"agent": chat, "turns": turns}}
    app = world_app.selectbox(key="sense27_market").set_value("일본").run()
    app.selectbox(key="sense27_product").set_value("가정용 에어컨").run()
    assert not app.exception and not app.error
    frame, = [f.value for f in app.chat_message[-1].dataframe if "이번 판정" in f.value]
    assert set(frame["항목"]) == {"ABS 공급 준비", "발주시차", "3개월 평균 생산지수"}
    assert frame.set_index("항목").loc["ABS 공급 준비"].tolist() == [result["decision"]["now"], "유지"]
    next(s for s in app.sidebar.selectbox if s.label == "대화 기록").set_value(0).run()
    assert not app.exception and not app.error


def test_confidence_followup_accepts_a_replay_with_the_original_lead(case_data):
    cases, _ = case_data
    chat = Conversation()
    chat.ask(cases["R81"]["turns"][0])
    reply = chat.ask("2026년 5월부터 9월까지 과거 판정을 재생해 주세요.")
    row = evaluate_replies(case_data, "R81", {2: reply})
    assert row["passed"], row["failures"]


def test_reason_followup_accepts_explanation_split_across_paragraphs(case_data):
    result = tools.judge_now(lead_months=2)
    row = result["scenarios"][0]
    answer = (f"**판단 이유**\n\n대상 생산 기간은 {row['window_start']}~{row['window_end']}입니다.\n\n"
              f"석 달 평균지수는 {row['window_index']:.1f}입니다.\n\n앞당김 기준선 {row['advance_threshold']:g} "
              "이상이므로 앞당김입니다.\n\n시장 초과율·일본 내 생산 몫에 적용한 값은 모든 시나리오에서 같습니다.")
    reply = tool_reply(answer, "judge_now", {"lead_months": 2})
    graded = evaluate_replies(case_data, "R76", {2: reply})
    assert graded["passed"], graded["failures"]
    repeat = Conversation().ask(case_data[0]["R76"]["turns"][0])
    repeat["answer"] = "**판단 이유**\n\n" + repeat["answer"]
    assert not evaluate_replies(case_data, "R76", {2: repeat})["passed"]

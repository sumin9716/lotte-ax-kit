"""채점기 자체의 회귀 검사. 가까운 수치를 서로 바꾸거나 같은 줄의 다른 행에서 빌려 올 수 없다."""
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace

import pytest
import yaml

from sense27 import evidence, scenarios, tools
from sense27.agent_app import Conversation

EVALS = Path(__file__).resolve().parents[1] / "evals"
grader = run_path(str(EVALS / "run_evals.py"))
check_tool_answer = grader["check_tool_answer"]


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
def test_reduction_followup_uses_each_scenarios_order_month(grade_turn, case_id, change, failure):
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

    row = grade_turn(case_id, 2 if case_id == "R29" else 3, edit)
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
    cases, known = case_data
    case = cases["R31"]
    chat = Conversation(provider="offline")
    # 마지막 응답만 앞선 근거 조회의 영향을 받지 않은 실제 판정 응답으로 대체한다.
    order_chat = Conversation(provider="offline")
    order_chat.ask(case["turns"][0])
    if keep_band:
        order_chat.ask(case["turns"][1])

    def ask(question):
        if question != case["turns"][-1]:
            return chat.ask(question)
        result = order_chat.ask(question)
        if ask_lead:
            result["answer"] += "\n발주시차를 알려 주세요."
        return result

    row = grader["evaluate_case"](case, SimpleNamespace(ask=ask), known)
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

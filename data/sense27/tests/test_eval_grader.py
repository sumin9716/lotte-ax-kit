"""채점기 자체의 회귀 검사. 가까운 수치를 서로 바꾸거나 같은 줄의 다른 행에서 빌려 올 수 없다."""
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace

import pytest
import yaml

from sense27 import evidence, tools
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
            if notice == "judge_now":
                change = {"param": "band_pct", "op": "set", "value": case["reject_band"]["value"]}
                args = {"lead_months": 2, "changes": [change]}
                result = tools.dispatch("judge_now", args)
                answer = result["error"]
                trace = [{"tool": "judge_now", "args": args, "result": result}]
            elif notice == "list_scenarios":
                result = tools.dispatch("list_scenarios", {})
                lower, upper = next(p["range"] for p in result["parameters"] if p["param"] == "band_pct")
                answer = f"판정 폭은 {lower}%부터 {upper}%까지 중에서 골라 주세요."
                trace = [{"tool": "list_scenarios", "args": {}, "result": result}]
        return {"answer": answer, "trace": trace, "provider": "offline"}

    row = grader["evaluate_case"](case, SimpleNamespace(ask=ask), known)
    assert row["passed"] == bool(notice), row["failures"]
    if not notice:
        assert any(f["turn"] == 2 and f["type"] == "input" for f in row["failures"])

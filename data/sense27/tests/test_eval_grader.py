"""채점기 자체의 회귀 검사. 가까운 수치를 서로 바꾸거나 같은 줄의 다른 행에서 빌려 올 수 없다."""
from pathlib import Path
from runpy import run_path

import pytest

check_tool_answer = run_path(str(Path(__file__).resolve().parents[1] / "evals" / "run_evals.py"))["check_tool_answer"]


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

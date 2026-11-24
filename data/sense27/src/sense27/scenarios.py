"""시나리오 정의(data/scenarios/*.yaml) 읽기, 검증, 조건 변경 적용. 계산은 하지 않는다."""
from __future__ import annotations

import copy
import math
from pathlib import Path

import yaml

from . import series

ROOT = Path(__file__).resolve().parents[2]
SCENARIO_PATH = ROOT / "data" / "scenarios" / "japan_rac_2027.yaml"
KINDS = ("FACT", "ESTIMATE", "ASSUMPTION")


class ScenarioError(ValueError):
    pass


def load(path: Path | None = None) -> dict:
    return yaml.safe_load((path or SCENARIO_PATH).read_text(encoding="utf-8"))


def list_scenarios(doc: dict | None = None) -> list[dict]:
    doc = doc or load()
    return [{"id": s["id"], "label": s["label"], "story": s.get("story", ""), "params": effective_params(s["id"], doc=doc)}
            for s in doc["scenarios"]]


def effective_params(scenario_id: str, changes: list[dict] | None = None, doc: dict | None = None) -> dict:
    """시나리오의 실제 계산값: 파라미터 기본값 ← 시나리오 지정값 ← 조건 변경(changes) 순으로 덮어쓴다."""
    doc = doc or load()
    found = [s for s in doc["scenarios"] if s["id"] == scenario_id]
    if not found:
        raise ScenarioError(f"없는 시나리오 '{scenario_id}'. 사용 가능: {', '.join(s['id'] for s in doc['scenarios'])}")
    params = {name: copy.deepcopy(spec["default"]) for name, spec in doc["parameters"].items()}
    params.update(found[0].get("params") or {})
    if changes is not None and not isinstance(changes, list):
        raise ScenarioError("가정 변경은 목록으로 입력해 주세요.")
    for ch in changes or []:
        if not isinstance(ch, dict):
            raise ScenarioError("각 가정 변경에는 param, op, value가 필요합니다.")
        name, op, val = ch.get("param"), ch.get("op", "set"), ch.get("value")
        if name not in doc["parameters"]:
            raise ScenarioError(f"없는 가정 '{name}'. 사용 가능: {', '.join(doc['parameters'])}")
        if val is None:
            raise ScenarioError("changes 항목에는 param과 value가 필요합니다")
        if op == "mult":
            if isinstance(params[name], str):
                raise ScenarioError(f"'{name}'은 달(YYYY-MM)이라 배수를 적용할 수 없습니다")
            if isinstance(val, bool):
                raise ScenarioError("가정의 배수는 숫자로 입력해 주세요.")
            val = params[name] * float(val)
        elif op != "set":
            raise ScenarioError("op는 set(값 지정) 또는 mult(배수) 중 하나")
        params[name] = _check_range(name, val, doc["parameters"][name])
    return params


def _check_range(name: str, val, spec: dict):
    lo, hi = spec["range"]
    if isinstance(lo, str):
        try:
            series.parse_ym(val)
        except ValueError as exc:
            raise ScenarioError(f"'{name}'은 YYYY-MM 형식이어야 합니다") from exc
    else:
        if isinstance(val, bool):
            raise ScenarioError(f"'{name}' 값은 숫자로 입력해 주세요.")
        val = float(val)
        if not math.isfinite(val):
            raise ScenarioError(f"'{name}' 값은 유한한 숫자여야 합니다.")
        if isinstance(spec["default"], int) and val.is_integer():
            val = int(val)
    if not lo <= val <= hi:
        raise ScenarioError(f"'{name}' 값 {val}이(가) 허용 범위 {lo}~{hi} 밖입니다")
    return val


def check_user_input(name: str, val, doc: dict | None = None):
    """사용자 입력(lead_months, kg_per_unit) 범위 확인. None은 그대로 돌려준다."""
    if val is None:
        return None
    if isinstance(val, bool) or (name == "lead_months" and type(val) is not int):
        raise ScenarioError(f"'{name}' 입력 형식을 확인해 주세요.")
    spec = (doc or load())["user_inputs"][name]
    lo, hi = spec["range"]
    if not lo <= float(val) <= hi:
        raise ScenarioError(f"'{name}' 값 {val}이(가) 허용 범위 {lo}~{hi} 밖입니다")
    return val


def validate(doc: dict | None = None, evidence_ids: set[str] | None = None) -> list[str]:
    """문제 목록을 돌려준다. 빈 리스트면 통과."""
    doc = doc or load()
    probs: list[str] = []
    for key in ("id", "question", "target", "baseline", "window", "parameters", "user_inputs", "scenarios", "counter_evidence"):
        if key not in doc:
            probs.append(f"시나리오 파일에 '{key}' 없음")
    if probs:
        return probs
    known = evidence_ids or set()

    def refs(where: str, ids):
        for i in ids or []:
            if evidence_ids is not None and i not in known:
                probs.append(f"{where}: 존재하지 않는 근거 id {i}")

    for name, spec in doc["parameters"].items():
        for field in ("label", "meaning", "kind", "default", "range", "basis"):
            if field not in spec:
                probs.append(f"가정 {name}: '{field}' 없음")
        if spec.get("kind") not in KINDS:
            probs.append(f"가정 {name}: kind는 {KINDS} 중 하나")
        if spec.get("kind") in ("FACT", "ESTIMATE") and not spec.get("anchors"):
            probs.append(f"가정 {name}: kind가 {spec.get('kind')}이면 근거(anchors)가 있어야 함")
        if spec.get("kind") == "ASSUMPTION" and "verified" not in spec:
            probs.append(f"가정 {name}: verified 표시 없음")
        refs(f"가정 {name}", spec.get("anchors"))
        try:
            _check_range(name, spec.get("default"), spec)
        except (ScenarioError, KeyError, TypeError, ValueError) as e:
            probs.append(f"가정 {name}: 기본값 오류 — {e}")
    for name, spec in doc["user_inputs"].items():
        if "default" in spec and spec["default"] is not None:
            probs.append(f"사용자 입력 {name}: 기본값을 두면 안 된다(내부 정보 추정 금지)")
    seen = set()
    for s in doc["scenarios"]:
        if s["id"] in seen:
            probs.append(f"시나리오 {s['id']}: id 중복")
        seen.add(s["id"])
        for name, val in (s.get("params") or {}).items():
            if name not in doc["parameters"]:
                probs.append(f"시나리오 {s['id']}: 없는 가정 '{name}'")
                continue
            try:
                _check_range(name, val, doc["parameters"][name])
            except ScenarioError as e:
                probs.append(f"시나리오 {s['id']}: {e}")
    refs("baseline", doc["baseline"].get("evidence"))
    refs("counter_evidence", doc["counter_evidence"])
    if not doc["counter_evidence"]:
        probs.append("counter_evidence가 비어 있음: 반대 근거가 1건 이상 있어야 한다")
    return probs


def unverified(doc: dict | None = None) -> list[str]:
    doc = doc or load()
    return [n for n, s in doc["parameters"].items() if s.get("kind") == "ASSUMPTION" and s.get("verified") is False]

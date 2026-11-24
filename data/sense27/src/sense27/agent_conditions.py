"""대화에서 사용자가 직접 준 조건을 구조화한다. 월·비율의 단위만 정규화한다."""
from __future__ import annotations

from dataclasses import dataclass, field
import re

from . import scenarios


@dataclass
class Context:
    scenario: str | None = None
    # 공통 조건과, 개별 변경을 한 경로의 전체 적용 조건을 보관한다.
    changes: list[dict] = field(default_factory=list)
    scenario_changes: dict[str, list[dict]] = field(default_factory=dict)
    lead: int | None = None
    kg: float | None = None
    pending: str | None = None
    replay_start: str | None = None
    replay_end: str | None = None
    judge_as_of: str | None = None
    last_was_judgment: bool = False
    band_to_confirm: str | None = None
    lead_to_confirm: int | None = None

    def changes_for(self, scenario_id):
        return self.scenario_changes.get(scenario_id, self.changes)

    def update_conditions(self, q, scenario_id, catalog, year, *, confirm_only=False):
        edits = parse_conditions(q, self.changes_for(scenario_id), catalog, year)
        if not edits:
            return False
        targets = {scenario_id: self.changes_for(scenario_id)}
        if scenario_id is None:
            targets.update(self.scenario_changes)
        updated = {sid: _apply_edits(prior, edits, catalog, sid) for sid, prior in targets.items()}
        if not confirm_only:
            if scenario_id is None:
                self.changes = updated.pop(None)
            self.scenario_changes.update(updated)
            self.scenario_changes = {sid: values for sid, values in self.scenario_changes.items() if values != self.changes}
        return True


MONTH_COUNTS = {"한": 1, "두": 2, "세": 3, "석": 3, "네": 4, "넉": 4, "다섯": 5, "여섯": 6}
DURATION = r"([+-]?\d+|" + "|".join(MONTH_COUNTS) + r")\s*(?:개\s*월|달)"
LEAD_NAME = r"(?:(?:발주\s*)?(?:시차|리드\s*타임)|발주가?\s*생산보다)"
LEAD_INPUT = LEAD_NAME + r"\s*(?:는|은|가|이|을|를|=|:)?\s*" + DURATION
BAND = r"(?:판[정단]\s*(?:폭|밴드)|band_pct)"
SHORT_BAND = re.compile(r"(?:그럼\s*)?폭\s*(?:을|은|이)?\s*(?P<value>[+-]?\d+(?:[.,]+\d+)*)\s*(?:%|퍼센트)?\s*"
                        r"(?:으?로(?:요|\s*(?:바꿔|해)(?:\s*(?:줘|주세요))?)?|이?면(?:요)?)?[?.!\s]*")
AMOUNT = r"(?<![\w.])([+-]?\d+(?:\.\d+)?)\s*(%|퍼센트|배|개월|달)?"
MONTH = r"(?:(20\d{2})\s*[-./년]\s*)?(\d{1,2})\s*월"
CONDITION_SEPARATOR = re.compile(r"[,;\n]|(?:이고서|이고|시작하고|그리고|하고\s+|이면서|이거나|하며)\s*")
UNLABELED_LEAD = re.compile(
    r"(?:(?:지금|현재)\s*)?(?:일본향\s*)?(?:ABS\s*)?"
    r"(?:(?:발주|주문|공급\s*준비)(?:\s*판[정단])?[은는을를]?\s*|판[정단][은는을를]?\s*)?"
    + DURATION + r"\s*(?:이?면|이?라면|으?로\s*(?:하면|바꾸면|(?P<ambiguous>보면)))", re.I)
_NAMES = {
    "remaining_excess_rate": r"초과율|시장\s*초과\s*비율",
    "payback_ratio": r"선구매\s*(?:율|비율|비중|몫)|선구매분|당겨\s*쓴\s*(?:비율|몫)",
    "rebound_start": r"반동.{0,6}(?:시작|시점)|반동이?\s*(?:20\d{2}년\s*)?\d+월|반납\s*시작",
    "payback_months": r"반납\s*(?:기간|속도)|반동\s*(?:기간|속도)|되돌려\s*주는\s*기간|반동[이은]?\s*\d+\s*(?:개월|달)에\s*걸쳐",
    "domestic_share_down": r"줄어드?는\s*물량|줄어들\s*때|줄\s*때|감소분|반동\s*(?:때|구간).{0,8}(?:일본|생산|몫)",
    "domestic_share_up": r"늘어?나는\s*물량|늘어날\s*때|늘\s*때|증가분|늘어난\s*물량",
    "band_pct": BAND,
}
_RESTORE = r"원래|되돌|복원|초기화|취소"
RATIO_PARAMS = {"remaining_excess_rate", "payback_ratio", "domestic_share_up", "domestic_share_down"}


class MissingBandValue(ValueError):
    """변경을 요청했지만 새 판정 폭을 읽을 수 없다."""


def duration(text):
    match = re.search(DURATION, text)
    if not match:
        return None
    raw = match[1]
    return MONTH_COUNTS[raw] if raw in MONTH_COUNTS else int(raw)


def conditional_lead(q: str) -> tuple[int, bool] | None:
    """기간 자체가 발주 질문의 조건인 경우에만 값과 확인 필요 여부를 돌려준다."""
    if re.search(LEAD_NAME, q):
        return None
    q = re.sub(r"^(?:그럼|그러면|만약에?)\s*,?\s*", "", q)
    if re.search(r"\d,[\d,]+\s*(?:개\s*월|달)", q):
        q = normalize_number_commas(q)
    for clause in CONDITION_SEPARATOR.split(q):
        clause = clause.strip()
        match = UNLABELED_LEAD.match(clause)
        if not match:
            continue
        if any(name in clause or re.search(pattern, clause) for name, pattern in _NAMES.items()):
            continue
        abbreviated = clause == q and re.fullmatch(r"(?:요)?[?.!\s]*", clause[match.end():])
        if abbreviated or re.search(r"발주|주문|판정|판단|앞당|공급\s*준비", q):
            return duration(match.group()), bool(match["ambiguous"])
    return None


def requests_new_lead(q):
    """명시적으로 새 시차를 주는 구절과 기존 시차를 그대로 쓰라는 구절을 구분한다."""
    label = re.search(LEAD_NAME, q)
    if not label:
        return False
    tail = q[label.end():].lstrip()
    if re.search(r"공표\s*$", q[:label.start()]) or re.match(r"(?:의\s*)?(?:근거|출처|뜻)", tail):
        return False
    if re.search(r"(?:같은|기존|이전)\s*$", q[:label.start()]) and re.match(r"(?:으?로|[을를]\s*(?:유지|적용))", tail):
        return False
    reuse = re.match(r"(?:(?:[을를은는이가만]|까지|으?로)\s*)?(?:그대로|동일|같게|유지|적용|반영|고려|감안)", tail)
    return not reuse


def inputs(q, ctx):
    """발주시차가 명시되거나 바로 앞에서 그 값을 물었을 때만 개월을 발주시차로 해석한다."""
    lead = re.search(LEAD_INPUT, q)
    if lead:
        tail = q[lead.end():]
        change = re.match(r"\s*(?:에서|말고|대신|→|->)\s*", tail)
        if change:
            tail = tail[change.end():]
            lead = re.match(DURATION, tail)
            if lead:
                tail = tail[lead.end():]
        # 범위나 반 달을 정수 하나로 잘라 이전 판정을 덮어쓰지 않는다.
        if re.match(r"\s*(?:[~～]|내지|반(?=[\s?.!이으은,달]|$))", tail):
            lead = None
    if not lead and ctx.pending in ("judge", "reduction", "tonnes", "replay"):
        lead = re.fullmatch(DURATION + r"(?:입니다|이에요|예요|로요|로)?[.?!\s]*", q)
    if lead:
        ctx.lead = duration(lead.group())
    qty = re.search(r"(?:대당|한\s*대(?:당|에)|1\s*대(?:당|에))\s*(?:ABS\s*)?(?:(?:사용량|투입량|중량)\s*(?:은|는|을|이|=|:)?\s*)?([+-]?\d+(?:\.\d+)?)\s*(kg|킬로그램|키로그램|g|그램|톤|t|[a-zA-Z]+)?", q, re.I)
    if qty:
        unit = (qty[2] or "").lower()
        scales = {"kg": 1, "킬로그램": 1, "키로그램": 1, "g": 0.001, "그램": 0.001, "톤": 1000, "t": 1000}
        if unit not in scales:
            raise ValueError("대당 ABS 사용량의 단위를 kg 또는 g으로 지정해 주십시오.")
        ctx.kg = float(qty[1]) * scales[unit]
    elif re.search(r"대당.{0,18}\d", q):
        raise ValueError("대당 ABS 사용량과 단위를 알려 주십시오. 예를 들어 ‘대당 3kg’처럼 입력할 수 있습니다.")
    return bool(lead), bool(qty)


def scenario_in(q, catalog):
    for item in catalog["scenarios"]:
        key = item["id"]
        if key.lower() in q.lower() or re.search(r"(?<![a-zA-Z])" + key[0] + r"(?:\s*시나리오|안|(?=의\s)|\b)", q, re.I):
            return key
    words = {"D": r"작은\s*선구매|소규모\s*선구매", "C": r"여름\s*(?:뒤|이후)|긴\s*반동",
             "B": r"빠른\s*반동|4월\s*(?:부터)?\s*반동\s*시나리오", "A": r"수요\s*유지|반동\s*(?:없음|없는|없는\s*경우)"}
    for prefix, pattern in words.items():
        if re.search(pattern, q):
            return next((s["id"] for s in catalog["scenarios"] if s["id"].startswith(prefix + "_")), None)
    return None


def _band_amount(clause):
    # 시차·기준월이 한 문장에 있어도 판정 폭에 붙은 값만 읽는다.
    before, tail = re.split(BAND, clause, maxsplit=1)
    tail = re.sub(r"^\s*[은는을를이가=:]?\s*(?:(?:기존|기본|현재)(?:값)?(?:인|의)?\s*)?", "", tail)
    first = re.match(AMOUNT, tail)
    if first:
        target = re.match(r"\s*(?:에서|부터|말고|대신|→|->)\s*", tail[first.end():])
        if target:
            value = re.match(AMOUNT, tail[first.end() + target.end():])
            if not value:
                raise MissingBandValue("변경할 판정 폭을 숫자로 알려 주십시오.")
            return value
        return first
    return re.search(AMOUNT + r"\s*(?:으?로|의)?\s*$", before)


def normalize_number_commas(text):
    """조건절을 나누기 전에 숫자 안의 천 단위 쉼표를 읽는다."""
    def ungroup(match):
        number = match.group()
        if "," not in number:
            return number
        if not re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", number):
            raise ValueError(f"‘{number}’의 쉼표 위치를 확인해 주십시오. 천 단위는 세 자리씩 묶고 소수점은 점(.)으로 입력해 주십시오.")
        return number.replace(",", "")

    return re.sub(r"\d+(?:[.,]+\d+)+", ungroup, text)


def parse_conditions(q, previous, catalog, year):
    """한 턴의 조건 변경을 순서대로 읽는다. 같은 공통 요청은 모든 대상에서 같은 축을 바꾼다."""
    known = {p["param"]: p for p in catalog["parameters"]}
    edits = []
    # 쉼표 외에 한국어 접속 어미로 연결한 복수 조건도 분리한다.
    if re.search(BAND, q):
        q = normalize_number_commas(q)
    clauses = CONDITION_SEPARATOR.split(q)
    for clause in clauses:
        names = [n for n, pattern in _NAMES.items() if n in known and
                 (n in clause or re.search(pattern, clause))]
        if not names and re.search(r"일본\s*(?:내\s*)?(?:생산|공장)\s*(?:의\s*)?(?:몫|비중)", clause):
            active = {c["param"] for c in previous if c["param"].startswith("domestic_share_")}
            if len(active) == 1:
                names = list(active)
            else:
                raise ValueError("늘어나는 물량과 줄어드는 물량 중 어느 쪽의 일본 내 생산 몫을 바꿀지 알려 주십시오.")
        if not names and re.search(r"(?:모든|전부|전체)\s*(?:조건|가정)?", clause) and re.search(_RESTORE, clause):
            edits.append({"op": "restore_all"})
            continue
        if len(names) > 1:
            raise ValueError("가정마다 이름과 값을 쉼표로 나누어 주십시오.")
        if not names:
            continue
        name = names[0]
        if re.search(_RESTORE, clause):
            edits.append({"param": name, "op": "restore"})
            continue
        if name == "rebound_start":
            dates = re.findall(r"(20\d{2})[-./](\d{1,2})(?!\d)", clause) or re.findall(MONTH, clause)
            if not dates:
                continue
            y, m = dates[-1]
            value = f"{y or year}-{int(m):02d}"
            op = "set"
        else:
            match = _band_amount(clause) if name == "band_pct" else re.search(AMOUNT, clause.replace(name, " "))
            if not match:
                if re.search("절반|반으로", clause):
                    op, value = "mult", 0.5
                elif re.search(r"두\s*배|두배", clause):
                    op, value = "mult", 2
                elif name == "band_pct" and re.search(BAND + r"\s*[을를=:]|바[꾸꿔]|변경|조정|넓|좁|늘[리려]|줄[이여]|면", clause):
                    raise MissingBandValue("적용할 판정 폭을 숫자와 퍼센트로 알려 주십시오.")
                else:
                    continue
            else:
                value = float(match[1])
                unit = match[2]
                if name == "band_pct" and unit in ("개월", "달"):
                    raise ValueError("판정 폭은 퍼센트로 알려 주십시오.")
                op = "mult" if unit == "배" else "set"
                if unit in ("%", "퍼센트") and name in RATIO_PARAMS:
                    value /= 100
                if name == "payback_months" and op == "set":
                    if not value.is_integer():
                        raise ValueError("반납 기간은 정수 개월로 지정해 주십시오.")
                    value = int(value)
        edits.append({"param": name, "op": op, "value": value})
    return edits


def _apply_edits(previous, edits, catalog, scenario_id):
    """복원은 대화 상태에서 처리하고, 도구로 전달할 set·mult만 남긴다."""
    new = list(previous)
    for edit in edits:
        if edit["op"] == "restore_all":
            new.clear()
            continue
        if edit["op"] in ("set", "restore"):
            new = [c for c in new if c["param"] != edit["param"]]
        if edit["op"] != "restore":
            new.append(edit)
    band_changes = [change for change in new if change["param"] == "band_pct"]
    if band_changes:
        # 발주시차를 기다리는 동안에도 실제 판정과 같은 시나리오별 범위 검사를 거친 값만 보관한다.
        known = {p["param"]: p for p in catalog["parameters"]}
        doc = {"parameters": known, "scenarios": catalog["scenarios"]}
        try:
            ids = [scenario_id] if scenario_id else [s["id"] for s in doc["scenarios"]]
            for sid in ids:
                scenarios.effective_params(sid, band_changes, doc)
        except scenarios.ScenarioError as exc:
            # 검증기가 거절한 실제 폭에는 배수로 변경한 결과도 포함됩니다.
            outside = re.fullmatch(r"'band_pct' 값 (\S+)이\(가\) 허용 범위 .+ 밖입니다", str(exc))
            if outside:
                lo, hi = known["band_pct"]["range"]
                raise scenarios.ScenarioError(
                    f"입력한 판정 폭 {outside[1]}%는 허용 범위 {lo}~{hi}%를 벗어났습니다. "
                    "범위 안의 판정 폭을 입력해 주십시오."
                ) from exc
            reason = str(exc).replace("'band_pct'", "판정 폭(%)")
            raise scenarios.ScenarioError(f"{reason}. 범위 안의 판정 폭을 입력해 주십시오.") from exc
    return new

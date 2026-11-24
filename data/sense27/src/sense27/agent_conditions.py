"""대화에서 사용자가 직접 준 조건을 구조화한다. 월·비율의 단위만 정규화한다."""
from __future__ import annotations

from dataclasses import dataclass, field
import re

from . import scenarios


@dataclass
class Context:
    scenario: str | None = None
    changes: list[dict] = field(default_factory=list)
    lead: int | None = None
    kg: float | None = None
    pending: str | None = None
    replay_start: str | None = None
    replay_end: str | None = None
    judge_as_of: str | None = None
    last_was_judgment: bool = False
    band_to_confirm: str | None = None


DURATION = r"([+-]?\d+|한|두|세|네)\s*(?:개\s*월|달)"
LEAD_INPUT = r"(?:(?:발주\s*)?(?:시차|리드\s*타임)|발주가?\s*생산보다)\s*(?:는|은|가|이|을|를|=|:)?\s*" + DURATION
BAND = r"(?:판[정단]\s*(?:폭|밴드)|band_pct)"
SHORT_BAND = re.compile(r"(?:그럼\s*)?폭\s*(?:을|은|이)?\s*(?P<value>[+-]?\d+(?:[.,]+\d+)*)\s*(?:%|퍼센트)?\s*"
                        r"(?:으?로(?:요|\s*(?:바꿔|해)(?:\s*(?:줘|주세요))?)?|이?면(?:요)?)?[?.!\s]*")
AMOUNT = r"(?<![\w.])([+-]?\d+(?:\.\d+)?)\s*(%|퍼센트|배|개월|달)?"
MONTH = r"(?:(20\d{2})\s*[-./년]\s*)?(\d{1,2})\s*월"
_NAMES = {
    "remaining_excess_rate": r"초과율|시장\s*초과\s*비율",
    "payback_ratio": r"선구매\s*(?:율|비율|비중|몫)|선구매분|당겨\s*쓴\s*(?:비율|몫)",
    "rebound_start": r"반동.{0,6}(?:시작|시점)|반동이?\s*(?:20\d{2}년\s*)?\d+월|반납\s*시작",
    "payback_months": r"반납\s*(?:기간|속도)|반동\s*(?:기간|속도)|되돌려\s*주는\s*기간",
    "domestic_share_down": r"줄어드?는\s*물량|줄어들\s*때|줄\s*때|감소분|반동\s*(?:때|구간).{0,8}(?:일본|생산|몫)",
    "domestic_share_up": r"늘어?나는\s*물량|늘어날\s*때|늘\s*때|증가분|늘어난\s*물량",
    "band_pct": BAND,
}
_RESTORE = r"원래|되돌|복원|초기화|취소"
RATIO_PARAMS = {"remaining_excess_rate", "payback_ratio", "domestic_share_up", "domestic_share_down"}


def duration(text):
    words = {"한": 1, "두": 2, "세": 3, "네": 4}
    match = re.search(DURATION, text)
    if not match:
        return None
    raw = match[1]
    return words.get(raw) if not raw.lstrip("+-").isdigit() else int(raw)


def inputs(q, ctx):
    """발주시차가 명시되거나 바로 앞에서 그 값을 물었을 때만 개월을 발주시차로 해석한다."""
    lead = re.search(LEAD_INPUT, q)
    if not lead and ctx.pending in ("judge", "reduction", "tonnes", "replay"):
        lead = re.fullmatch(DURATION + r"(?:입니다|이에요|예요|로요|로)?[.?!\s]*", q)
    if lead:
        ctx.lead = duration(lead.group())
    qty = re.search(r"(?:대당|한\s*대(?:당|에)|1\s*대(?:당|에))\s*(?:ABS\s*)?(?:(?:사용량|투입량|중량)\s*(?:은|는|을|이|=|:)?\s*)?([+-]?\d+(?:\.\d+)?)\s*(kg|킬로그램|키로그램|g|그램|톤|t|[a-zA-Z]+)?", q, re.I)
    if qty:
        unit = (qty[2] or "").lower()
        scales = {"kg": 1, "킬로그램": 1, "키로그램": 1, "g": 0.001, "그램": 0.001, "톤": 1000, "t": 1000}
        if unit not in scales:
            raise ValueError("대당 ABS 사용량의 단위를 kg 또는 g으로 지정해 주세요.")
        ctx.kg = float(qty[1]) * scales[unit]
    elif re.search(r"대당.{0,18}\d", q):
        raise ValueError("대당 ABS 사용량과 단위를 알려 주세요. 예를 들어 ‘대당 3kg’처럼 입력할 수 있습니다.")
    return bool(lead), bool(qty)


def scenario_in(q, catalog):
    for item in catalog["scenarios"]:
        key = item["id"]
        if key.lower() in q.lower() or re.search(r"(?<![a-zA-Z])" + key[0] + r"(?:\s*시나리오|안|\b)", q, re.I):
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
                raise ValueError("변경할 판정 폭을 숫자로 알려 주세요.")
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
            raise ValueError(f"‘{number}’의 쉼표 위치를 확인해 주세요. 천 단위는 세 자리씩 묶고 소수점은 점(.)으로 써 주세요.")
        return number.replace(",", "")

    return re.sub(r"\d+(?:[.,]+\d+)+", ungroup, text)


def parse_conditions(q, ctx, catalog, year):
    """가정을 매번 새로 평가한다. set은 기존 같은 축을 교체하고 mult는 이전 상태에 누적된다."""
    known = {p["param"]: p for p in catalog["parameters"]}
    previous = list(ctx.changes)
    new = list(ctx.changes)
    touched = False
    # 쉼표 외에 한국어 접속 어미로 연결한 복수 조건도 분리한다.
    if re.search(BAND, q):
        q = normalize_number_commas(q)
    clauses = re.split(r"[,;\n]|(?:이고|시작하고|이고서|그리고|하고\s+|이면서|이거나|하며)\s*", q)
    for clause in clauses:
        names = [n for n, pattern in _NAMES.items() if n in known and
                 (n in clause or re.search(pattern, clause))]
        if not names and re.search(r"일본\s*(?:내\s*)?(?:생산|공장)\s*(?:의\s*)?(?:몫|비중)", clause):
            active = {c["param"] for c in previous if c["param"].startswith("domestic_share_")}
            if len(active) == 1:
                names = list(active)
            else:
                raise ValueError("늘어나는 물량과 줄어드는 물량 중 어느 쪽의 일본 내 생산 몫을 바꿀까요?")
        if not names and re.search(r"(?:모든|전부|전체)\s*(?:조건|가정)?", clause) and re.search(_RESTORE, clause):
            new = []
            touched = True
            continue
        if len(names) > 1:
            raise ValueError("가정마다 이름과 값을 쉼표로 나누어 주세요.")
        if not names:
            continue
        name = names[0]
        if re.search(_RESTORE, clause):
            new = [c for c in new if c["param"] != name]
            touched = True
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
                else:
                    continue
            else:
                value = float(match[1])
                unit = match[2]
                if name == "band_pct" and unit in ("개월", "달"):
                    raise ValueError("판정 폭은 퍼센트로 알려 주세요.")
                op = "mult" if unit == "배" else "set"
                if unit in ("%", "퍼센트") and name in RATIO_PARAMS:
                    value /= 100
                if name == "payback_months" and op == "set":
                    if not value.is_integer():
                        raise ValueError("반납 기간은 정수 개월로 지정해 주세요.")
                    value = int(value)
        if op == "set":
            new = [c for c in new if c["param"] != name]
        new.append({"param": name, "op": op, "value": value})
        touched = True
    band_changes = [change for change in new if change["param"] == "band_pct"]
    if touched and band_changes:
        # 발주시차를 기다리는 동안에도 실제 판정과 같은 시나리오별 범위 검사를 거친 값만 보관한다.
        doc = {"parameters": known, "scenarios": catalog["scenarios"]}
        try:
            for scenario in doc["scenarios"]:
                scenarios.effective_params(scenario["id"], band_changes, doc)
        except scenarios.ScenarioError as exc:
            reason = str(exc).replace("'band_pct'", "판정 폭(%)")
            raise scenarios.ScenarioError(f"{reason}. 범위 안의 판정 폭을 다시 알려 주세요.") from exc
    return new, touched

"""① 전망 엔진 — 시나리오별 2027년 일본 내 월별 생산과 ABS 수요지수.

**미구현 상태다. Codex 세션 S1이 채운다.** 계산식은 docs/03_아키텍처.md 3절, 합격 기준은 tests/contract/test_forecast_contract.py.
함수 이름·인자·반환 키는 다른 세션(판정, 런타임, 평가)이 이미 쓰고 있으므로 바꾸지 않는다.
바꿔야 하면 AGENTS.md의 '인터페이스 변경 절차'를 따른다.

원칙
- 결정적이다. 같은 입력이면 같은 출력. 난수·현재 시각·네트워크를 쓰지 않는다.
- 숫자는 series / baseline / scenarios 모듈에서만 가져온다. 이 파일에 통계 값을 직접 적지 않는다.
- 가정으로 계산한 값에는 가정 목록을 붙여 내보낸다. 회사 내부 값(점유율·판매량)의 기본값을 두지 않는다.
"""
from __future__ import annotations

_TODO = "① 전망 엔진 미구현 — docs/03_아키텍처.md 3절과 tests/contract/를 보고 구현한다 (Codex S1)"


def path(scenario_id: str, changes: list[dict] | None = None, as_of: str | None = None) -> dict:
    """시나리오의 월별 경로. 마지막 실적 다음 달부터 2028-03(target.compute_until)까지.

    as_of("YYYY-MM")를 주면 그 달까지의 실적만 쓴다(과거 시점 재생용). None이면 최신 실적까지.

    반환
      months      ["2026-10", ..., "2028-03"] (as_of가 없을 때)
      baseline    기준선 생산(대)
      production  시나리오 생산(대)
      index       production / baseline × 100
      params, derived   run()과 같은 뜻
    """
    raise NotImplementedError(_TODO)


def run(scenario_id: str, changes: list[dict] | None = None, lead_months: int | None = None,
        kg_per_unit: float | None = None, as_of: str | None = None) -> dict:
    """시나리오 하나의 2027년 전망. path()에서 2027년 열두 달을 잘라 낸 것이다.

    인자
      scenario_id   data/scenarios/japan_rac_2027.yaml의 시나리오 id
      changes       조건 변경 목록 [{"param": 가정 이름, "op": "set"|"mult", "value": 값}] — scenarios.effective_params로 적용
      lead_months   소재 발주시차(개월, 0~3). 사용자가 준 값만. None이면 abs_index를 내지 않는다
      kg_per_unit   대당 ABS 사용량(kg). 사용자가 준 값만. None이면 abs_tonnes를 내지 않는다

    반환 (모든 리스트는 months와 같은 순서, 길이 12)
      scenario     {"id", "label", "params": 실제 계산에 쓴 가정 값}
      months       ["2027-01", ..., "2027-12"]
      baseline     기준선 생산(대) — baseline.monthly("production")
      production   시나리오 생산(대), 0 미만으로 내려가지 않는다
      index        production / baseline × 100
      abs_index    일본 생산 연동 ABS 수요지수 = lead_months개월 뒤 달의 index. lead_months가 None이면 None
      abs_tonnes   lead_months개월 뒤 달의 production × kg_per_unit ÷ 1000 (톤). 둘 중 하나라도 None이면 None
      as_of        계산에 쓴 마지막 실적 달
      lead_months  입력값 그대로
      year_total   {"baseline": 합계, "production": 합계, "index": 비율×100}
      derived      {"excess_observed": 관측된 시장 초과분(대), "excess_remaining": 남은 기간 가정분(대),
                    "excess_total": 합계, "prebuy_units": 선구매 규모 = payback_ratio × excess_total,
                    "payback_window": [시작 달, 끝 달] 또는 None(반동 없음)}
      band         {"pct": 판정 폭, "basis": 설명}
      assumptions  [{"param", "label", "value", "kind", "verified", "anchors"}] — 계산에 쓴 가정 전부
      evidence     계산에 쓴 통계의 근거 카드 id
      notes        읽는 사람이 알아야 할 한계(범위, 기준선 오차 등)
    """
    raise NotImplementedError(_TODO)


def what_if(scenario_id: str, changes: list[dict], lead_months: int | None = None) -> dict:
    """조건을 바꾸기 전과 후.

    반환
      before, after   run()의 결과 전체
      changed         [{"param", "before", "after"}]
      delta           {"production": 달별 차이(대) 12개, "index": 달별 차이(포인트) 12개,
                       "year_total_pct": 연간 생산 합계의 변화율(%)}
    """
    raise NotImplementedError(_TODO)


def compare(lead_months: int | None = None) -> dict:
    """정의된 시나리오 전부를 한 표로.

    반환
      months      ["2027-01", ..., "2027-12"]
      baseline    기준선 생산(대) 12개
      scenarios   [{"id", "label", "production", "index", "abs_index", "year_total_index", "prebuy_units",
                    "first_month_below_band": index가 100 - band_pct 아래로 처음 내려가는 달 또는 None}]
      spread      달마다 시나리오 간 index의 [최소, 최대]
    """
    raise NotImplementedError(_TODO)

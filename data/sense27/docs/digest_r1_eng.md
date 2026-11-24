# 전망 엔진의 독립 구현 대조

2026년 11월 24일, 동일 명세에서 세 후보를 독립 구현했다. 세 후보 모두 전망 계약 27개를 통과했다. 별도 검증자가 아래 입력 1,524개에 대해 출력을 대조했다.

- 연간 전망 960건은 네 시나리오, 스무 가정 조합, 발주시차 0~3개월, 세 실적 기준월을 조합했다. A·B는 전부 일치했다. 과거 두 기준월의 640건에서 C는 관측 초과분 합계가 0.25대씩 달랐다.
- 월별 경로 240건 중 과거 160건에서 같은 반올림 차이를 확인했다. 가정 변경 320건은 세 후보가 절대오차 0.000001 이내에서 일치했고 시나리오 비교 4건의 결과도 일치했다.
- 통합본은 관측 초과분을 합한 후 한 번 반올림한다. 7월 재생에 8~9월 실적을 인용하던 문제를 고쳤고, 과거에 확인 가능한 출처를 별도로 표시한다. 반납률이 0이면 반동 가중치를 적용하지 않는다.

2026년 9월 실적과 기본 가정에서 2027년 연간 생산지수는 수요 유지 103.06, 빠른 반동 95.43, 늦고 긴 반동 101.59, 작은 선구매·빠른 반동 99.79다. 빠른 반동 시작을 4월에서 7월로 옮기면 98.66이고 연간 물량은 변경 전보다 3.39% 증가한다. 루트에서 `make sense-demo`로 재현한다.

## 기준선과 가정의 민감도(2026-11-24)

2026년 9월 실적을 바탕으로 11월에 일본향 ABS 공급 준비를 앞당길지 살폈다. 발주시차를 2개월로 두면 이 발주에 대응하는 생산 기간은 2027년 1~3월이다. **판정 폭 10%에서는 기준선 다섯 가지 모두 ‘앞당김’이다. 15%에서는 ‘유지’ 2건, ‘앞당김’ 3건으로 갈린다.**

### 표 1. 평년 기준선에 따른 초과분과 발주 판정

일본 경제산업성 생산동태통계에서 4.0kW 이하 분리형 에어컨 실내기의 제조사 판매와 일본 내 생산을 사용했다. 급증 전 편향은 2025년 1~8월 각 달의 `실적 ÷ 동월 기준선 − 1`을 단순 평균한 값이다. 누적 초과분은 2025년 9월~2026년 9월의 월별 `실적 − 동월 기준선`을 더한 값이다. [저장한 월별 원자료](../data/series/japan_ac_production_monthly_meti.csv)

| 동월 기준선 | 급증 전 판매 편향 | 급증 전 생산 편향 | 누적 판매 초과분(대) | 누적 생산 초과분(대) | 일본 내 생산 몫 | 최근 3개월 판매 초과율 | 2027년 1~3월 평균지수 | 10% 판정 | 15% 판정 |
|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| (a) 2021~2024년 · 현재 | +12.02% | −1.80% | 1,842,784 | 267,240 | 14.5% | 43.0% | 112.71 | 앞당김 | 유지 |
| (b) 2022~2024년 | +12.13% | +1.39% | 1,724,433 | 302,140 | 17.5% | 34.8% | 112.97 | 앞당김 | 유지 |
| (c) 2023~2024년 | +9.56% | +4.22% | 1,486,952 | 416,531 | 28.0% | 30.0% | 118.62 | 앞당김 | 앞당김 |
| (d) 2024년 | +2.49% | +5.31% | 1,085,250 | 420,902 | 38.8% | 22.2% | 119.79 | 앞당김 | 앞당김 |
| (e) 2021~2024년 · 급증 전 수준 보정 | 0.00% | 0.00% | 1,105,103 | 321,691 | 29.1% | 27.6% | 118.67 | 앞당김 | 앞당김 |

현재 기준선은 급증 전부터 판매를 낮게, 생산을 높게 잡았다. 기준선을 분모로 보면 판매 실적은 평균 12.02% 높고 생산 실적은 1.80% 낮았다. (e)는 이 수준 차이를 반영해 (a)의 열두 달 판매 기준선에 `1.1201797602403545`, 생산 기준선에 `0.9820134813705845`를 각각 곱했다. 누적 판매 초과분 약 184만 대와 일본 내 생산 몫 14.5%는 (a)에 따른 값이다. (e)에서는 판매 초과분이 약 111만 대로 줄고 생산 초과분은 늘어 생산 몫이 29.1%가 된다.

일본 내 생산 몫은 누적 생산 초과분을 누적 판매 초과분으로 나눈 값이다. 최근 판매 초과율은 2026년 7~9월 각 달의 판매 초과율을 단순 평균했다. 판정 도구와 같이 두 비율을 소수 셋째 자리로 반올림하고 허용 범위를 적용했다. 월별 지수는 `100 + 100 × 생산 몫 × 판매 초과율 × 동월 판매 기준선 ÷ 동월 생산 기준선`이다. 1~3월 세 지수의 단순 평균이 110 이상이면 폭 10%에서, 115 이상이면 폭 15%에서 ‘앞당김’이다. [관측값 계산](../src/sense27/signals.py) · [발주 판정](../src/sense27/judge.py)

### 표 2. B 시나리오에서 가정 하나를 바꿨을 때의 지수와 판정

‘4월부터 빠른 반동’의 기본 연간 생산지수는 95.43, 1~3월 평균지수는 112.71이다. 각 행에서 가정 하나만 허용 범위의 낮은 값과 높은 값으로 바꿨다. 화살표는 그 입력 순서다. 연간지수는 `연간 생산 합계 ÷ 연간 기준선 생산 합계 × 100`이고, 변화 폭은 반올림 전 양 끝 지수의 절대 차이다. 판정 폭을 바꾸는 마지막 행 외에는 10% 폭을 적용했다. [가정별 허용 범위](../data/scenarios/japan_rac_2027.yaml) · [조건 변경 계산](../src/sense27/forecast.py)

| 바꾼 가정 | 낮은 값 → 높은 값 | 연간 생산지수 | 연간 변화 폭(포인트) | 1~3월 평균지수 | 1~3월 변화 폭(포인트) | 11월 발주 판정 |
|---|---|---|---:|---|---:|---|
| 줄어드는 물량 중 일본 내 생산 몫(D-03) | 5% → 50% | 100.43 → 76.74 | 23.68 | 112.71 → 112.71 | 0.00 | 앞당김 → 앞당김 |
| 초과분 중 선구매 비율 | 0% → 100% | 103.06 → 92.16 | 10.90 | 112.71 → 112.71 | 0.00 | 앞당김 → 앞당김 |
| 늘어나는 물량 중 일본 내 생산 몫(D-02) | 5% → 50% | 93.42 → 102.91 | 9.49 | 104.38 → 143.81 | 39.43 | 유지 → 앞당김 |
| 반동의 반납 기간 | 6개월 → 48개월 | 92.97 → 101.15 | 8.18 | 112.71 → 112.71 | 0.00 | 앞당김 → 앞당김 |
| 반동 시작 월 | 2027-04 → 2027-12 | 95.43 → 102.41 | 6.99 | 112.71 → 112.71 | 0.00 | 앞당김 → 앞당김 |
| 남은 선구매 기간의 판매 초과율 | 0% → 100% | 95.07 → 95.90 | 0.83 | 100.00 → 129.55 | 29.55 | 유지 → 앞당김 |
| 판정 폭 | 5% → 25% | 95.43 → 95.43 | 0.00 | 112.71 → 112.71 | 0.00 | 앞당김 → 유지 |

연간 생산지수를 가장 크게 움직인 가정은 줄어드는 물량 중 일본 내 생산 몫(D-03, 23.68포인트)이다. 다음은 초과분 중 선구매 비율(10.90포인트)과 늘어나는 물량 중 일본 내 생산 몫(9.49포인트)이다. 반동은 가장 일러도 4월부터여서, 1~3월 생산지수를 움직여 지금의 발주 판정을 바꾸는 가정은 늘어나는 물량 중 일본 내 생산 몫과 남은 기간의 판매 초과율이다. 판정 폭은 같은 1~3월 평균지수 112.71에서도 행동 기준을 바꾼다. [사람이 결정할 가정 D-02·D-03](DECISIONS.md)

### 해석의 한계와 남은 결정

수준 보정에는 급증 전 8개월을 사용했다. (e)의 편향 0.00%는 그 기간에 수준을 맞춘 결과다. 다른 기간의 예측 정확도와 초과분 중 실제 선구매 비중은 이번 분석으로 확인할 수 없다. 표 2는 B 시나리오에서 가정 하나씩 바꾼 결과다. 여러 가정의 동시 변화와 각 값의 발생 확률은 평가하지 않았다.

발표 전 모델 변경은 없으며, 기준선과 시나리오 파일은 바꾸지 않았다. 리드는 기준선 보정 채택 여부와 D-03의 기본값을 사람이 결정할 사항으로 넘긴다.

### 재현 명령

작업 기준 커밋은 `839b62a`다. 저장소 루트에서 실행하면 두 표의 행이 출력된다. 표 1의 대안 기준선은 판정 도구를 호출하는 동안 메모리에서만 적용한다. 스크립트는 원자료에서 계산한 평균지수와 네 시나리오의 판정을 대조하고, 표 2의 양 끝값마다 `what_if`의 1~3월 지수와 `judge_now`의 발주 판정도 확인한다.

```bash
cd data/sense27
PYTHONPATH=src ../../.venv/bin/python -B - <<'PY'
from contextlib import nullcontext
from math import isclose
from statistics import mean
from unittest.mock import patch
from sense27 import series, scenarios, tools

date, sid = "2026-09", "B_fast_from_april"
spec = scenarios.load()["parameters"]
actual = {k: series.meti(k, as_of=(2026, 9)) for k in ("sales", "production")}
pre = series.month_range((2025, 1), (2025, 8))
surge = series.month_range((2025, 9), (2026, 9))

def rate(k, months, base):
    return mean(actual[k][y, m] / base[k][m] - 1 for y, m in months)

def bound(name, x):
    lo, hi = spec[name]["range"]
    return max(lo, min(hi, round(x, 3)))

def action(x, band):
    return "앞당김" if x >= 100 + band else "축소" if x <= 100 - band else "유지"

def change(name, value):
    return [{"param": name, "op": "set", "value": value}]

for tag, start in zip("abcde", [2021, 2022, 2023, 2024, 2021]):
    base = {k: {m: mean(v[y, m] for y in range(start, 2025)) for m in range(1, 13)}
            for k, v in actual.items()}
    if tag == "e":
        for k in actual:
            factor = 1 + rate(k, pre, base)
            print("보정배수", k, factor)
            base[k] = {m: v * factor for m, v in base[k].items()}
    sales, prod = [sum(v[y, m] - base[k][m] for y, m in surge) for k, v in actual.items()]
    assert sales > 0
    share = bound("domestic_share_up", prod / sales)
    recent = bound("remaining_excess_rate", rate("sales", surge[-3:], base))
    index = mean(100 + 100 * share * recent * base["sales"][m] / base["production"][m]
                 for m in (1, 2, 3))
    print(tag, *(f"{100 * rate(k, pre, base):z.2f}%" for k in actual),
          round(sales), round(prod), f"{share:.1%}", f"{recent:.1%}", f"{index:.2f}",
          action(index, 10), action(index, 15))
    ctx = nullcontext() if tag == "a" else patch("sense27.baseline.monthly", side_effect=lambda k, *args: base[k])
    with ctx:
        for band in (10, 15):
            j = tools.judge_now(2, date, change("band_pct", band))
            assert j["order_month"] == "2026-11" and j["decision"]["now"] == action(index, band)
            assert all(isclose(index, r["window_index"], abs_tol=1e-10, rel_tol=0) for r in j["scenarios"])
            assert (round(sales), round(prod)) == tuple(j["observed"]["excess"][k] for k in ("sales_units", "production_units"))

def indices(r):
    assert r["as_of"] == date and r["months"][:3] == ["2027-01", "2027-02", "2027-03"]
    return r["year_total"]["index"], mean(r["index"][:3])

print("B 기본", *indices(tools.run_forecast(sid)))
for name, param in spec.items():
    rows = []
    for val in param["range"]:
        changes = change(name, val)
        r = tools.what_if(sid, changes)["after"]
        year, q1 = indices(r)
        j = tools.judge_now(2, date, changes)
        assert all(isclose(q1, s["window_index"], abs_tol=1e-10, rel_tol=0) for s in j["scenarios"])
        assert j["decision"]["now"] == action(q1, r["band"]["pct"])
        rows.append((year, q1, j["decision"]["now"]))
    (yl, ql, al), (yh, qh, ah) = rows
    print(name, *param["range"], f"{yl:.2f}→{yh:.2f}", f"{abs(yh-yl):.2f}",
          f"{ql:.2f}→{qh:.2f}", f"{abs(qh-ql):.2f}", al, ah)
PY
```

## 평년 기준선 결정 자료(D-03)

발표 전에는 현행 기준선을 쓴다. 선택할 안은 첫 행의 **2021~2024년 동월 평균**과 마지막 행의 **급증 전 수준 보정**이다. **발주시차 2개월·판정 폭 10%에서는 다섯 기준선 모두 앞당김**이다. 폭 15%에서는 2021~2024년 평균과 2022~2024년 평균에서 유지, 나머지 세 기준선에서 앞당김이다. [D-03 결정 기록](DECISIONS.md)

| 동월 기준선 | 급증 전 편향(판매 / 생산) | 누적 판매 초과분(대) | 생산 초과분 ÷ 판매 초과분 | 최근 3개월 판매 초과율 | 1~3월 평균지수 | 판정(폭 10% / 15%) | 2027년 연간 생산지수(A / B / C / D) |
|---|---:|---:|---:|---:|---:|---|---|
| 2021~2024년 평균 · 현행 | +12.02% / −1.80% | 1,842,784 | 14.5% | 43.0% | 112.71 | 앞당김 / 유지 | 103.06 / 95.43 / 101.59 / 99.79 |
| 2022~2024년 평균 | +12.13% / +1.39% | 1,724,433 | 17.5% | 34.8% | 112.97 | 앞당김 / 유지 | 103.06 / 95.51 / 101.57 / 99.82 |
| 2023~2024년 평균 | +9.56% / +4.22% | 1,486,952 | 28.0% | 30.0% | 118.62 | 앞당김 / 앞당김 | 103.28 / 95.99 / 101.82 / 100.16 |
| 2024년 동월 실적 | +2.49% / +5.31% | 1,085,250 | 38.8% | 22.2% | 119.79 | 앞당김 / 앞당김 | 103.47 / 97.06 / 102.18 / 100.72 |
| 현행 평균 × 급증 전 월별 (실적 ÷ 기준선)의 평균, 판매·생산별 | 0.00% / 0.00% | 1,105,103 | 29.1% | 27.6% | 118.67 | 앞당김 / 앞당김 | 103.49 / 97.40 / 102.32 / 100.88 |

발주시차 2개월에서 D-01 표 B의 ‘목표 3개월 평균지수’는 이 표의 2027년 1~3월 평균지수다. 앱은 소수 첫째 자리까지 표시하므로 현행 기준선의 112.71은 112.7로 보이고, 수준 보정안을 적용하면 118.67은 118.7로 보인다. [D-01 표 B](digest_r2_judge.md#판정-폭-결정-자료d-01)<br>편향은 2025년 1~8월의 월별 `실적 ÷ 기준선 − 1` 평균, 누적은 2025년 9월~2026년 9월, 최근은 2026년 7~9월이다. 2027년 1~3월 판정은 각 기준선의 관측 비율을 쓴다. 연간지수는 시나리오 가정을 고정하고 기준선만 바꾼 값이다. A는 수요 유지, B는 4월 반동, C는 여름 뒤 긴 반동, D는 작은 선구매·빠른 반동이다. [편향·초과분·판정 재현](#재현-명령)

- **현행 유지 시 발표 문장** “급증 전부터 제조사 판매가 평년보다 평균 12.02% 높았으므로, 누적 판매 초과분 약 184만 대에는 기존의 수준 차이도 포함될 수 있어요.”
- **수준 보정의 장단** 급증 전부터 판매와 생산에 각각 있던 기준선 편향을 없앤다. 보정에 쓴 8개월의 편향은 정의상 0%이며, 이 기간이 이후의 정상 수준을 대표하는지는 불확실하다.

수준 보정을 채택하면 누적 판매 초과분은 약 184만→111만 대, 생산 몫은 14.5%→29.1%(E-JP-008), 최근 판매 초과율은 43.0%→27.6%(E-JP-009)다. 연간 네 경로는 표의 마지막 열로 갱신한다. 새 관측 비율을 연간 시나리오 가정에도 반영할지는 별도 결정이다.

과거 검증에서 조건부 전망 / 평년의 물량 가중 오차율(WAPE)은 발주 익월 10건에서 8.97% / 9.74%→8.65% / 10.49%(E-JP-221), 같은 10개 실적 기준월에서 1~3개월 뒤를 본 30건에서 7.25% / 7.21%→7.75% / 8.00%(E-JP-222)다. E-JP-005의 2025년 생산 평균 절대 백분율 오차는 5.05%→5.56%이며, 보정안은 평가 연도의 1~8월로 수준을 맞췄다. E-JP-007의 28/60개월은 2021~2025년의 각 연도를 하나씩 뺀 비교여서 기준선만 바꾸면 그대로다.

현행에서 수준 보정으로 바꾸면 전망 계약의 `test_shape` 월 기준선 48개, `test_months_before_april_follow_domestic_share_up` 생산값 12개, `test_excess_is_observed_part_plus_assumed_part` 물량 4개, 판정 계약의 `test_action_follows_three_month_window_and_band` 평균지수 16개가 자동 재계산된다. 교체할 고정 통계 기대값은 0개다. 다섯 안 모두 41/41 통과했다. 보정안의 일반 데이터 검사는 기존 카드·실적 기대값에서 9건이 실패했다. [test_forecast_contract.py](../tests/contract/test_forecast_contract.py) · [test_judge_contract.py](../tests/contract/test_judge_contract.py) · [test_data.py](../tests/test_data.py)

<details><summary>연간지수·과거 오차율 재현 명령 (1697a13, 저장소 루트)</summary>

```bash
PYTHONPATH=data/sense27/src .venv/bin/python -B - <<'PY'
from runpy import run_path
from statistics import mean
from unittest.mock import patch
from sense27 import baseline, series, tools
for start, adjust in [(2021, False), (2022, False), (2023, False), (2024, False), (2021, True)]:
    base = {k: baseline.monthly(k, tuple(range(start, 2025))) for k in ("sales", "production")}
    for k, months in base.items():
        factor = mean(series.meti(k)[2025, m] / months[m] for m in range(1, 9)) if adjust else 1
        base[k] = {m: v * factor for m, v in months.items()}
    with patch.object(baseline, "monthly", lambda k="production", *args: base[k]):
        print(start, adjust, " / ".join(f"{s['year_total_index']:.2f}" for s in tools.compare_scenarios()["scenarios"]))
        print("E-JP-005/007", baseline.backtest(2025)["same_month_mean"], baseline.noise("production", 1)["over_10pct"])
        groups = run_path("data/sense27/evals/backtest_prebuy.py")["evaluate"]()["groups"]
        for g in ("origin+3", "balanced_origin+1..3"):
            print(g, " / ".join(f"{groups[g]['metrics'][k]['WAPE_pct']:.2f}" for k in ("conditioned", "same_month_mean")))
PY
```
</details>

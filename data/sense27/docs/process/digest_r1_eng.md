# 전망 엔진의 독립 구현 대조

2026년 11월 24일, 동일 명세에서 세 후보를 독립 구현했다. 세 후보 모두 전망 계약 27개를 통과했다. 별도 검증자가 아래 입력 1,524개에 대해 출력을 대조했다.

- 연간 전망 960건은 네 시나리오, 스무 가정 조합, 발주시차 0~3개월, 세 실적 기준월을 조합했다. A·B는 전부 일치했다. 과거 두 기준월의 640건에서 C는 관측 초과분 합계가 0.25대씩 달랐다.
- 월별 경로 240건 중 과거 160건에서 같은 반올림 차이를 확인했다. 가정 변경 320건은 세 후보가 절대오차 0.000001 이내에서 일치했고 시나리오 비교 4건의 결과도 일치했다.
- 통합본은 관측 초과분을 합한 후 한 번 반올림한다. 7월 재생에 8~9월 실적을 인용하던 문제를 고쳤고, 과거에 확인 가능한 출처를 별도로 표시한다. 반납률이 0이면 반동 가중치를 적용하지 않는다.

2026년 9월 실적과 기본 가정에서 2027년 연간 생산지수는 수요 유지 103.06, 빠른 반동 95.43, 늦고 긴 반동 101.59, 작은 선구매·빠른 반동 99.79다. 빠른 반동 시작을 4월에서 7월로 옮기면 98.66이고 연간 물량은 변경 전보다 3.39% 증가한다. 루트에서 `make sense-demo`로 재현한다.

## 기준선과 가정의 민감도(2026-11-24)

2026년 9월 실적을 바탕으로 11월에 일본향 ABS 공급 준비를 앞당길지 살폈다. 발주시차를 2개월로 두면 이 발주에 대응하는 생산 기간은 2027년 1~3월이다. **판정 폭 10%에서는 기준선 다섯 가지 모두 ‘앞당김’이다. 15%에서는 ‘유지’ 2건, ‘앞당김’ 3건으로 갈린다.**

### 표 1. 평년 기준선에 따른 초과분과 발주 판정

일본 경제산업성 생산동태통계에서 4.0kW 이하 분리형 에어컨 실내기의 제조사 판매와 일본 내 생산을 사용했다. 급증 전 편향은 2025년 1~8월 각 달의 `실적 ÷ 동월 기준선 − 1`을 단순 평균한 값이다. 누적 초과분은 2025년 9월~2026년 9월의 월별 `실적 − 동월 기준선`을 더한 값이다. [저장한 월별 원자료](../../data/series/japan_ac_production_monthly_meti.csv)

| 동월 기준선 | 급증 전 판매 편향 | 급증 전 생산 편향 | 누적 판매 초과분(대) | 누적 생산 초과분(대) | 일본 내 생산 몫 | 최근 3개월 판매 초과율 | 2027년 1~3월 평균지수 | 10% 판정 | 15% 판정 |
|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| (a) 2021~2024년 · 현재 | +12.02% | −1.80% | 1,842,784 | 267,240 | 14.5% | 43.0% | 112.71 | 앞당김 | 유지 |
| (b) 2022~2024년 | +12.13% | +1.39% | 1,724,433 | 302,140 | 17.5% | 34.8% | 112.97 | 앞당김 | 유지 |
| (c) 2023~2024년 | +9.56% | +4.22% | 1,486,952 | 416,531 | 28.0% | 30.0% | 118.62 | 앞당김 | 앞당김 |
| (d) 2024년 | +2.49% | +5.31% | 1,085,250 | 420,902 | 38.8% | 22.2% | 119.79 | 앞당김 | 앞당김 |
| (e) 2021~2024년 · 급증 전 수준 보정 | 0.00% | 0.00% | 1,105,103 | 321,691 | 29.1% | 27.6% | 118.67 | 앞당김 | 앞당김 |

현재 기준선은 급증 전부터 판매를 낮게, 생산을 높게 잡았다. 기준선을 분모로 보면 판매 실적은 평균 12.02% 높고 생산 실적은 1.80% 낮았다. (e)는 이 수준 차이를 반영해 (a)의 열두 달 판매 기준선에 `1.1201797602403545`, 생산 기준선에 `0.9820134813705845`를 각각 곱했다. 누적 판매 초과분 약 184만 대와 일본 내 생산 몫 14.5%는 (a)에 따른 값이다. (e)에서는 판매 초과분이 약 111만 대로 줄고 생산 초과분은 늘어 생산 몫이 29.1%가 된다.

일본 내 생산 몫은 누적 생산 초과분을 누적 판매 초과분으로 나눈 값이다. 최근 판매 초과율은 2026년 7~9월 각 달의 판매 초과율을 단순 평균했다. 판정 도구와 같이 두 비율을 소수 셋째 자리로 반올림하고 허용 범위를 적용했다. 월별 지수는 `100 + 100 × 생산 몫 × 판매 초과율 × 동월 판매 기준선 ÷ 동월 생산 기준선`이다. 1~3월 세 지수의 단순 평균이 110 이상이면 폭 10%에서, 115 이상이면 폭 15%에서 ‘앞당김’이다. [관측값 계산](../../src/sense27/signals.py) · [발주 판정](../../src/sense27/judge.py)

### 표 2. B 시나리오에서 가정 하나를 바꿨을 때의 지수와 판정

‘4월부터 빠른 반동’의 기본 연간 생산지수는 95.43, 1~3월 평균지수는 112.71이다. 각 행에서 가정 하나만 허용 범위의 낮은 값과 높은 값으로 바꿨다. 화살표는 그 입력 순서다. 연간지수는 `연간 생산 합계 ÷ 연간 기준선 생산 합계 × 100`이고, 변화 폭은 반올림 전 양 끝 지수의 절대 차이다. 판정 폭을 바꾸는 마지막 행 외에는 10% 폭을 적용했다. [가정별 허용 범위](../../data/scenarios/japan_rac_2027.yaml) · [조건 변경 계산](../../src/sense27/forecast.py)

| 바꾼 가정 | 낮은 값 → 높은 값 | 연간 생산지수 | 연간 변화 폭(포인트) | 1~3월 평균지수 | 1~3월 변화 폭(포인트) | 11월 발주 판정 |
|---|---|---|---:|---|---:|---|
| 줄어드는 물량 중 일본 내 생산 몫(D-03) | 5% → 50% | 100.43 → 76.74 | 23.68 | 112.71 → 112.71 | 0.00 | 앞당김 → 앞당김 |
| 초과분 중 선구매 비율 | 0% → 100% | 103.06 → 92.16 | 10.90 | 112.71 → 112.71 | 0.00 | 앞당김 → 앞당김 |
| 늘어나는 물량 중 일본 내 생산 몫(D-02) | 5% → 50% | 93.42 → 102.91 | 9.49 | 104.38 → 143.81 | 39.43 | 유지 → 앞당김 |
| 반동의 반납 기간 | 6개월 → 48개월 | 92.97 → 101.15 | 8.18 | 112.71 → 112.71 | 0.00 | 앞당김 → 앞당김 |
| 반동 시작 월 | 2027-04 → 2027-12 | 95.43 → 102.41 | 6.99 | 112.71 → 112.71 | 0.00 | 앞당김 → 앞당김 |
| 남은 선구매 기간의 판매 초과율 | 0% → 100% | 95.07 → 95.90 | 0.83 | 100.00 → 129.55 | 29.55 | 유지 → 앞당김 |
| 판정 폭 | 5% → 25% | 95.43 → 95.43 | 0.00 | 112.71 → 112.71 | 0.00 | 앞당김 → 유지 |

연간 생산지수를 가장 크게 움직인 가정은 줄어드는 물량 중 일본 내 생산 몫(D-03, 23.68포인트)이다. 다음은 초과분 중 선구매 비율(10.90포인트)과 늘어나는 물량 중 일본 내 생산 몫(9.49포인트)이다. 반동은 가장 일러도 4월부터여서, 1~3월 생산지수를 움직여 지금의 발주 판정을 바꾸는 가정은 늘어나는 물량 중 일본 내 생산 몫과 남은 기간의 판매 초과율이다. 판정 폭은 같은 1~3월 평균지수 112.71에서도 행동 기준을 바꾼다. [사람이 결정할 가정 D-02·D-03](../DECISIONS.md)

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

발표 전에는 현행 기준선을 쓴다. 선택할 안은 첫 행의 **2021~2024년 동월 평균**과 마지막 행의 **급증 전 수준 보정**이다. **발주시차 2개월·판정 폭 10%에서는 다섯 기준선 모두 앞당김**이다. 폭 15%에서는 2021~2024년 평균과 2022~2024년 평균에서 유지, 나머지 세 기준선에서 앞당김이다. [D-03 결정 기록](../DECISIONS.md)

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

현행에서 수준 보정으로 바꾸면 전망 계약의 `test_shape` 월 기준선 48개, `test_months_before_april_follow_domestic_share_up` 생산값 12개, `test_excess_is_observed_part_plus_assumed_part` 물량 4개, 판정 계약의 `test_action_follows_three_month_window_and_band` 평균지수 16개가 자동 재계산된다. 교체할 고정 통계 기대값은 0개다. 다섯 안 모두 41/41 통과했다. 보정안의 일반 데이터 검사는 기존 카드·실적 기대값에서 9건이 실패했다. [test_forecast_contract.py](../../tests/contract/test_forecast_contract.py) · [test_judge_contract.py](../../tests/contract/test_judge_contract.py) · [test_data.py](../../tests/test_data.py)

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

## 발표 3장 · 시나리오를 발주 판단에 쓴 이유

**본문 막대그래프.** 일본 내 4.0kW 이하 분리형 실내기 생산량을 대상으로 한다. 주석 문안은 “2025년 9월까지의 실적으로 그해 11월 시점의 전망을 재생해 2026년 1~9월 실적과 비교했습니다. 예측 시점은 한 번이며, 물량가중 절대오차율(WAPE)은 낮을수록 정확합니다.”

| 모형 | 2026년 1~9월 WAPE | 실적보다 낮게 예측한 달 |
|---|---:|---:|
| 선구매 시나리오 모형 | 9.06% | 4/9 |
| 최근 최대 4개년 동월 평균 | 10.64% | 9/9 |
| 기본 Attention-LSTM | 19.16% | 9/9 |
| 트리 부스팅 | 19.95% | 9/9 |

**질의응답 참고.** 2024년과 2025년 9월 실적에서 각각 다음 해를 예측한 21개월 비교다. 선구매 시나리오의 관측 재생은 2025년 9월 실적부터 가능하다. 아래 표의 LSTM은 재조정 버전이며, 이 버전을 위와 같은 9개월로 평가하면 17.68%다. [평가 설계와 산출 명령](../../README.md#attention-lstm과-트리-부스팅-비교)

| 모형 | 2025년 1월~2026년 9월 WAPE | 실적보다 낮게 예측한 달 |
|---|---:|---:|
| 최근 최대 4개년 동월 평균 | 7.58% | 16/21 |
| 세 모델 혼합 | 13.02% | 20/21 |
| 재조정 Attention-LSTM | 14.98% | 20/21 |
| 트리 부스팅 | 16.78% | 20/21 |

최근 동월 평균은 2027년 1~3월 평균지수 99.75를 제시한다. 시나리오로는 조건을 바꾼 발주 결과까지 확인할 수 있다. 발주시차 2개월·판정 폭 10%에서 늘어나는 물량의 일본 내 생산 몫을 14.5%에서 10%로 두면 112.71·앞당김이 108.76·유지가 된다. B의 반동 시작을 4월에서 7월로 늦추면 1~3월 지수는 112.71이고 첫 축소 발주월은 2027년 3월에서 5월로 바뀐다. 선구매 비율을 0으로 두면 B에는 계산 기간 중 축소 발주월이 없다.

## 2019년·2014년 세율 인상 전후

**표 1. 기준선은 직전 한 해의 동월이다.** 2019년 METI에 쓸 수 있는 직전 연도는 2018년뿐이다. 출하도 2019년 사례는 2018년, 2014년 사례는 2013년에 고정했다. +10% 초과월은 인상 연도 1월부터 인상 전월까지 골랐다. 순초과율은 초과분 합계 ÷ 기준 물량 합계다.

| 계열·인상월 | 선구매 후보월 | 순초과분(대) | 순초과율 | 월별 초과율의 단순평균 | 표 2의 부족분 ÷ 순초과분 |
|---|---|---:|---:|---:|---:|
| 제조사 판매 · 2019-10 | 직전 3개월 · 7~9월 | −225,862 | −11.24% | −0.57% | 양의 초과분 없음 |
| 제조사 판매 · 2019-10 | +10% 초과 · 4·9월 | +120,759 | +16.41% | +16.45% | 363.71% |
| 국내 출하 · 2019-10 | 직전 3개월 · 7~9월 | −220,364 | −7.02% | +6.08% | 양의 초과분 없음 |
| 국내 출하 · 2019-10 | +10% 초과 · 1·4·5·8·9월 | +664,927 | +20.00% | +20.16% | 36.66% |
| 국내 출하 · 2014-04 | 직전 3개월 · 1~3월 | +409,844 | +24.98% | +28.90% | 245.11% |
| 국내 출하 · 2014-04 | +10% 초과 · 1·2월 | +355,825 | +39.82% | +39.74% | 282.32% |

**표 2.** 인상월부터 찾아 기준선을 처음 연속으로 밑돈 기간을 집계했다. 해가 바뀌어도 기준 연도는 같다. 2020년 4월에는 판매와 출하가 기준선을 회복했고 이후에는 코로나 영향도 섞인다. 국내 출하에는 수입품도 포함된다.

| 계열 | 첫 연속 미달 기간 | 개월 | 부족분 합계(대) | 누적 부족분이 표 1의 양의 초과분에 처음 도달한 때 |
|---|---|---:|---:|---|
| 제조사 판매 · 2019 | 2019-10~2020-03 | 6 | 439,207 | 2019-12 · 미달 3개월째 |
| 국내 출하 · 2019 | 2019-10~2020-03 | 6 | 243,786 | 미도달 · 초과분의 36.66% |
| 국내 출하 · 2014 | 2014-05~12 | 8 | 1,004,562 | 두 정의 모두 2014-07 · 미달 3개월째 |

S2 독립 계산과 2019년 7~9월 판매 순초과분 −225,862대, 이후 6개월의 판매 부족분 439,207대·생산 부족분 274,319대, 부족분의 생산 몫 62.46%가 일치했다. E-JP-220의 10월 판매 −43.4%·생산 +17.6%는 9월 대비 전월비다. [METI 과거 월보](../../data/series/jp_ac_production_historical_meti.csv) · [공업회 국내 출하](../../data/series/jp_household_ac_shipments_monthly_industry.csv)

**사용 등급은 질의응답이다.** 가격이 정해진 날 바뀐 두 사건에서도 기간 선택에 따라 반납률이 달라진다. 사업자별·구분별로 연간 출하 대수를 가중해 효율을 평가하는 2027년 규제의 반동 비율·기간은 시나리오 가정으로 둔다. [공식 규정 E-JP-100](../../data/evidence/japan_rac.jsonl)

저장소 루트의 재현 명령은 `sed -n '/^# S1 표 계산 시작$/,/^# S1 표 계산 끝$/p' data/sense27/docs/process/digest_r1_eng.md | PYTHONPATH=data/sense27/src .venv/bin/python -B -`이다. [계산 코드](#원자료로-두-자료-재현)

## 2027년 혼합 전망과 네 시나리오의 월별 생산량

2026년 9월 실적 기준 일본 내 4.0kW 이하 분리형 실내기, 단위 대. 혼합은 앱에 발행한 월별 정수값이다. 범위 안팎은 이 값을 네 기본 시나리오의 반올림 전 최저·최고와 비교했으며 표의 경계는 1대로 반올림했다. [혼합 전망 JSON](../../data/models/production_ensemble_2027.json) · [네 경로 계산](../../src/sense27/forecast.py)

| 생산월 | 혼합 전망 | 시나리오 최저 | 시나리오 최고 | 혼합의 위치 |
|---|---:|---:|---:|---|
| 2027-01 | 193,993 | 222,866 | 222,866 | 하한 미만 |
| 2027-02 | 208,194 | 235,988 | 235,988 | 하한 미만 |
| 2027-03 | 259,269 | 309,351 | 309,351 | 하한 미만 |
| 2027-04 | 320,394 | 303,996 | 323,685 | 범위 안 |
| 2027-05 | 304,380 | 281,403 | 310,425 | 범위 안 |
| 2027-06 | 332,779 | 326,540 | 370,568 | 범위 안 |
| 2027-07 | 297,818 | 277,239 | 316,801 | 범위 안 |
| 2027-08 | 157,335 | 141,618 | 162,996 | 범위 안 |
| 2027-09 | 174,492 | 139,553 | 157,694 | 상한 초과 |
| 2027-10 | 175,295 | 164,836 | 178,243 | 범위 안 |
| 2027-11 | 178,259 | 164,575 | 179,820 | 범위 안 |
| 2027-12 | 190,119 | 170,437 | 188,953 | 상한 초과 |

연간 혼합은 2,792,327대로 시나리오 범위 2,738,402~2,957,390대 안에 있다. 1~3월 평균지수는 같은 2021~2024년 동월 생산을 100으로 두었을 때 최근 동월 평균 단독 99.75, 혼합 97.31, 선구매 시나리오 112.71이다. 시나리오가 3월까지 공통으로 두는 선구매 가정 때문에 이 세 달의 네 경로가 겹친다.

## 원자료로 두 자료 재현

위 재현 명령은 아래 코드를 실행한다. 세율 사례에는 고정한 한 해의 같은 달을, 2027년 비교에는 저장한 혼합 전망과 `compare_scenarios` 출력을 사용한다.

```python
# S1 표 계산 시작
from itertools import takewhile
from statistics import mean
import json
import pandas as pd
from sense27 import series, tools

root = series.SERIES_DIR
meti = pd.read_csv(root / "jp_ac_production_historical_meti.csv", dtype={"item_code": str})
meti = meti.query("item_code == '0113' and unit == '台'").pivot(index="period", columns="measure", values="value")
ship = pd.read_csv(root / "jp_household_ac_shipments_monthly_industry.csv", index_col="month")["shipments_units"]
for data, year, event in [(meti["販売数量"], 2019, "2019-10"), (ship, 2019, "2019-10"), (ship, 2014, "2014-04")]:
    data = data.sort_index()
    base = pd.Series({m: data[f"{year - 1}-{m[5:]}"] for m in data.index})
    delta = data - base
    pre = delta[(delta.index >= f"{year}-01") & (delta.index < event)]
    after = delta[delta.index >= event]
    first = after[after < 0].index[0]
    run = list(takewhile(lambda m: delta[m] < 0, after.loc[first:].index))
    cumulative = -delta.loc[run].cumsum()
    deficit = cumulative.iloc[-1]
    print(data.name, event, run[0], run[-1], len(run), int(deficit))
    windows = [pre.tail(3), pre[10 * pre > base.loc[pre.index]]]
    for window in windows:
        normal = base.loc[window.index]
        excess = window.sum()
        reached = cumulative[cumulative >= excess] if excess > 0 else cumulative.iloc[:0]
        print(list(window.index), int(excess), f"{100 * excess / normal.sum():.2f}%",
              f"{100 * (window / normal).mean():.2f}%",
              f"{100 * deficit / excess:.2f}%" if excess > 0 else "양의 초과분 없음",
              reached.index[0] if len(reached) else "미도달")
    if data.name == "販売数量":
        production = meti["生産数量"]
        missing = sum(production[f"{year - 1}-{m[5:]}"] - production[m] for m in run)
        print("생산 부족분과 몫", int(missing), f"{100 * missing / deficit:.2f}%")
        print("10월 판매·생산 전월비", (meti[["販売数量", "生産数量"]].pct_change().loc[event] * 100).round(1).tolist())

snapshot = json.loads((root.parent / "models/production_ensemble_2027.json").read_text())
paths = tools.compare_scenarios()
assert paths["months"] == [r["month"] for r in snapshot["months"]]
for i, row in enumerate(snapshot["months"]):
    values = [s["production"][i] for s in paths["scenarios"]]
    low, high, blended = min(values), max(values), row["production_units"]
    position = "하한 미만" if blended < low else "상한 초과" if blended > high else "범위 안"
    print(row["month"], f"{blended:,}", f"{low:,.0f}", f"{high:,.0f}", position)
observed = series.meti("production", as_of=series.parse_ym(snapshot["observation_through"]))
seasonal_q1 = [mean(observed[k] for k in sorted(k for k in observed if k[1] == m)[-4:]) for m in (1, 2, 3)]
seasonal_index = mean(100 * value / base for value, base in zip(seasonal_q1, paths["baseline"][:3]))
print("1~3월 평균지수 · 계절 평균, 혼합, 시나리오", f"{seasonal_index:.2f}", snapshot["q1_mean_index"],
      f"{mean(paths['scenarios'][0]['index'][:3]):.2f}")
# S1 표 계산 끝
```

## 3장 방어 답변

| 멘토 질문 | 30초 안에 말할 답 |
|---|---|
| 계절 평균의 오차가 가장 작은데 왜 발주에는 시나리오를 쓰나요? | 21개월 검증에서 계절 평균의 오차는 7.58%로 가장 작았습니다. 그래서 비교 기준으로 씁니다. 이 방법이 보는 2027년 1~3월 생산지수는 99.75입니다. 구매팀은 반동이 늦어지면 언제 준비 물량을 줄일지도 물어요. 빠른 반동의 시작을 4월에서 7월로 늦추면, 발주시차 두 달에서 첫 축소 발주월이 3월에서 5월로 옮겨집니다. |
| LSTM을 더 조정하면 나아지지 않나요? 무엇을 해 보고 멈췄나요? | 은닉 유닛 수, 학습률, 드롭아웃, 최근 자료에 주는 가중치, 계절 평균과의 혼합 비중을 바꿔 봤습니다. 같은 21개월에서 오차는 16.43%에서 14.98%로 줄었고 계절 평균은 7.58%였습니다. 이미 결과를 본 기간이라 더 조정해도 새 기간의 성능은 알 수 없습니다. 다음 공표 실적으로 확인하겠습니다. |
| 늘어난 판매 중 일본 내 생산 몫 14.5%는 어디서 왔고, 틀리면 발주도 바뀌나요? | 2025년 9월~2026년 9월 생산이 평년보다 267,240대, 제조사 판매가 1,842,784대 많았습니다. 두 초과분을 나눈 값이 14.5%예요. 평년은 2021~2024년 동월 평균이고, 이 비율이 이어진다고 가정했습니다. 몫을 10%로 낮추면 발주시차 두 달·판정 폭 10%에서 1~3월 지수는 112.71에서 108.76으로, 11월 발주는 앞당김에서 유지로 바뀝니다. |
| 한 시점에서 아홉 달을 맞춰 보고 모형을 골랐다고 할 수 있나요? | 그 결과만으로 일반적인 정확도 순위는 정할 수 없습니다. 2025년 9월까지의 실적으로 그해 11월에 내다본 2026년 1~9월 오차는 선구매 모형 9.06%, 계절 평균 10.64%였습니다. 시나리오를 발주에 쓰는 이유는 생산 몫과 반동 가정을 바꿨을 때 어떤 발주 판단이 달라지는지 확인할 수 있기 때문입니다. |
| 모두 7~9월 급증을 낮게 봤는데 2027년 1~3월을 왜 믿나요? | 여름 석 달의 생산 합계를 선구매 모형도 실적보다 11.02% 낮게 봤습니다. 내년 1~3월의 실제 생산은 아직 모릅니다. 평균지수 112.71에는 최근의 판매 초과율과 생산 몫이 이어진다는 조건이 들어 있어요. 네 경로가 이 조건을 공유하므로 지수도 같습니다. 새 생산·판매 실적이 나오면 두 비율과 발주 판정을 다시 계산합니다. |

**답변 수치 재현.** 저장소 루트에서 실행한다. `SENSE27_RESULTS`는 동결된 실험 산출물 폴더다. 메인 작업 폴더에서 실행하면 `outputs/sense27`을 쓰고, S1 작업 폴더에서는 아래 경로를 쓴다. 백분율 오차는 월별 절대오차 합을 실적 합으로 나눈 값이고, 여름의 편향은 부호 있는 오차 합을 실적 합으로 나눈 값이다.

```sh
sed -n '/^# S1 방어 답변 계산 시작$/,/^# S1 방어 답변 계산 끝$/p' data/sense27/docs/process/digest_r1_eng.md |
  SENSE27_RESULTS=../lotte-ax-kit/outputs/sense27 PYTHONPATH=data/sense27/src .venv/bin/python -B -
```

<details><summary>저장한 실험 결과와 현행 도구를 읽는 계산 코드</summary>

```python
# S1 방어 답변 계산 시작
import json
import os
from pathlib import Path

import pandas as pd
from sense27 import tools

results = Path(os.environ.get("SENSE27_RESULTS", "outputs/sense27"))
bench = pd.read_csv(results / "forecast_benchmark/hindcasts.csv")
rolling = pd.read_csv(results / "production_ensemble/rolling_backtest.csv")
future = pd.read_csv(results / "production_ensemble/forecast_2027.csv").set_index("target_month")
tuning = json.loads((results / "forecast_tuning/tuning.json").read_bytes())
print("조정 후보와 선택", list(tuning["settings"]), tuning["residual_weights"], tuning["choices"]["lstm"]["model"])
print("선택에 쓴 실적 마감과 재비교 상태", tuning["selection_target_through"], tuning["secondary_status"])

def scores(rows, names):
    for name in names:
        error = rows[name] - rows["actual"]
        total = rows["actual"].sum()
        print(len(rows), name, f"WAPE {100 * error.abs().sum() / total:.2f}%",
              f"편향 {100 * error.sum() / total:+.2f}%", "과소예측", int((error < 0).sum()))

scores(rolling, ["seasonal_mean", "ensemble", "lstm_compact", "tree_original"])
scores(bench[bench.target_month.isin(rolling.target_month)], ["attention_lstm"])
nine = bench[bench.observation_origin.eq("2025-09") & bench.target_month.between("2026-01", "2026-09")]
models = ["existing_prebuy_replay", "seasonal_mean", "attention_lstm", "boosted_tree"]
scores(nine, models)
scores(nine[nine.target_month.ge("2026-07")], models)

paths = tools.compare_scenarios()
normal = pd.Series(paths["baseline"], index=paths["months"])
q1 = 100 * future.loc["2027-01":"2027-03", "seasonal_mean"] / normal.loc["2027-01":"2027-03"]
print("계절 평균의 1~3월 평균지수", f"{q1.mean():.2f}")
excess = tools.observed_signals("2026-09")["excess"]
print(excess["window"], excess["basis"], excess["production_units"], excess["sales_units"],
      excess["domestic_share"], excess["sales_excess_rate_last3"])
for changes in ([], [{"param": "domestic_share_up", "op": "set", "value": 0.10}],
                [{"param": "rebound_start", "op": "set", "value": "2027-07"}]):
    rows = tools.judge_now(lead_months=2, as_of="2026-09", changes=changes)["scenarios"]
    for row in rows:
        print(changes, row["id"], row["band_pct"], f'{row["window_index"]:.2f}',
              row["action_now"], row["reduce_order_from"])
# S1 방어 답변 계산 끝
```

</details>

## 판정이 바뀌는 조건

2026년 9월 실적으로 본 2026년 11월 발주다. 아래 표는 조건별로 `judge_now`를 한 번씩 호출해 해당 응답에 든 기간·지수·판정을 옮겼다. 평균지수는 대상 석 달의 월별 생산지수를 단순평균한 도구 값이며 표는 소수 둘째 자리, 앱은 첫째 자리로 표시한다. 평년은 2021~2024년 동월 평균이다.

**가. 실제 발주시차에 따라 어느 달의 생산을 준비하는가** (판정 폭 10%)

| 발주시차 | 대상 생산 기간 | 평균지수 | 11월 발주 판정 |
|---|---|---|---|
| 0개월 | 2026-11~2027-01 | 111.40 | 네 경로 모두 앞당김 |
| 1개월 | 2026-12~2027-02 | 111.87 | 네 경로 모두 앞당김 |
| 2개월 | 2027-01~2027-03 | 112.71 | 네 경로 모두 앞당김 |
| 3개월 | 2027-02~2027-04 | A·C 108.89 / B 106.86 / D 108.02 | 네 경로 모두 유지 |
| 4개월 | — | — | `ScenarioError: 'lead_months' 값 4이(가) 허용 범위 0~3 밖입니다` |

**나. 같은 전망에서 구매 담당자가 판정 폭을 바꾸면** (발주시차 2개월, 2027년 1~3월 생산)

| 판정 폭 | 축소 기준선(이하) | 앞당김 기준선(이상) | 평균지수 | 네 경로의 판정 |
|---|---:|---:|---:|---|
| 8% | 92 | 108 | 112.71 | 앞당김 |
| 10% | 90 | 110 | 112.71 | 앞당김 |
| 12% | 88 | 112 | 112.71 | 앞당김 |
| 13% | 87 | 113 | 112.71 | 유지 |
| 15% | 85 | 115 | 112.71 | 유지 |

**다. 관측한 비율이 남은 선구매 기간에 달라진다면** (발주시차 2개월, 판정 폭 10%, 한 번에 한 가정만 변경)

| 늘어난 제조사 판매 중 일본 내 생산 몫 | 평년 대비 제조사 판매 초과율 | 2027년 1~3월 평균지수 | 네 경로의 판정 |
|---|---|---:|---|
| 14.5% (관측) | 43% (관측) | 112.71 | 앞당김 |
| 12% | 43% | 110.51 | 앞당김 |
| 10% | 43% | 108.76 | 유지 |
| 8% | 43% | 107.01 | 유지 |
| 14.5% | 30% | 108.86 | 유지 |
| 14.5% | 20% | 105.91 | 유지 |

**라. 어느 발주월부터 줄이는가** (발주시차 2개월, 판정 폭 10%, 관측 비율 적용)

| 시나리오 | 첫 축소 발주월 | 검사한 마지막 발주월 |
|---|---|---|
| A 수요 유지 (반동 없음) | 검사 기간 중 없음 | 2027-11 |
| B 4월부터 빠른 반동 | 2027-03 | 2027-11 |
| C 여름 뒤 긴 반동 | 검사 기간 중 없음 | 2027-11 |
| D 작은 선구매, 빠른 반동 | 검사 기간 중 없음 | 2027-11 |

**발표자 문안.** “두 달 시차로 보는 내년 1~3월 지수는 112.71입니다. 폭 10%의 기준선 110을 넘어 앞당기지만, 폭을 13%로 넓히거나 실제 시차가 석 달이면 네 경로 모두 유지입니다. 늘어난 판매 중 일본 내 생산 몫 14.5%는 2025년 9월부터 2026년 9월까지, 판매 초과율 43%는 최근 석 달의 실적으로 좁혔습니다. 두 달 시차·폭 10%에서도 생산 몫을 10%로 낮추거나 판매 초과율을 30%로 낮추면 유지입니다. 구매 담당자는 실제 발주시차를 입력하고 재고비·결품비로 폭을 정합니다. 앞으로 두 관측 비율이 이어지는지, 반동이 언제 시작되는지는 새 실적으로 확인합니다.”

**재현 명령** (저장소 루트). 첫 명령은 네 표에 사용한 도구 응답을, 둘째는 전망 경로에서 독립 계산한 D-11 대조 결과를 출력한다.

```sh
sed -n '/^# S1 조건표 시작$/,/^# S1 조건표 끝$/p' data/sense27/docs/process/digest_r1_eng.md |
  PYTHONPATH=data/sense27/src .venv/bin/python -B -
sed -n '/^# S1 D11 대조 시작$/,/^# S1 D11 대조 끝$/p' data/sense27/docs/process/digest_r1_eng.md |
  PYTHONPATH=data/sense27/src .venv/bin/python -B -
```

<details><summary>표에 사용한 도구 호출과 표시 자릿수</summary>

```python
# S1 조건표 시작
from sense27 import tools

def query(lead=2, band=10, **assumptions):
    changes = [{"param": key, "op": "set", "value": val}
               for key, val in {"band_pct": band, **assumptions}.items()]
    return tools.dispatch("judge_now", dict(as_of="2026-09", lead_months=lead, changes=changes))

def show(label, result, keys):
    if "error" in result:
        print(label, result["error"])
        return
    print(label, result["order_month"], result["decision"]["now"])
    for row in result["scenarios"]:
        print(row["id"], *(f"{row[k]:.2f}" if k == "window_index" else row[k] for k in keys))

window = ("window_start", "window_end", "window_index", "action_now")
for lead in (0, 1, 2, 3, 4):
    show(f"시차 {lead}", query(lead=lead), window)
for band in (8, 10, 12, 13, 15):
    show(f"폭 {band}", query(band=band), ("reduce_threshold", "advance_threshold", "window_index", "action_now"))
for change in ({}, {"domestic_share_up": 0.12}, {"domestic_share_up": 0.10},
               {"domestic_share_up": 0.08}, {"remaining_excess_rate": 0.30}, {"remaining_excess_rate": 0.20}):
    result = query(**change)
    if not change:
        obs = result["observed"]["excess"]
        print("관측 생산 몫·판매 초과율", obs["domestic_share"], obs["sales_excess_rate_last3"])
    show(change, result, window)
show("축소 검사", query(), ("reduce_order_from", "reduce_checked_until", "path_end"))
# S1 조건표 끝
```

</details>

<details><summary>D-11 독립 대조 방법과 실행 코드</summary>

재생 가능한 2024년 3월~2026년 9월의 31개 실적월과 `as_of`를 생략한 최신 호출을 대조했다. 2,304개 조합 중 4개월 시차 384건은 명세대로 거절됐다. 나머지 1,920건의 네 경로 7,680행(수치 2,688행, 세 필드 모두 `None` 4,992행)에서 불일치는 0건이었다. 별도로 경로 끝 28행, 선구매 시작 전 두 비율을 모두 지정한 4행도 대조했다. 수입 3개월 신호가 쌓이기 전인 최초 38개 실적월에는 재생 시작월을 안내하는 오류가 나왔다.

기대 구간은 생산 실적월에 공표 시차와 발주시차를 더하고 달력상 연속된 석 달을 직접 골랐다. 두 관측 비율은 원자료로 다시 구해 허용 범위를 적용했다. 기대 지수는 그 조건의 `forecast.path`에서 대상 석 달의 지수를 찾아 단순평균했다. 실제값은 `judge_now`의 각 행에 있는 `window_start`, `window_end`, `window_index`를 읽었다. 인덱스 허용 절대오차는 1e-12다.

`judge_now`는 호출 하나의 `changes`를 네 경로에 공통 적용한다. B 전용 변경은 메모리에서 시나리오 설정 사본의 B 반동 시작을 7월, 반납 기간을 18개월로 바꿔 검사한다. 실제 자료에서는 생산 경로가 충분히 길므로, 경로 끝 검사는 메모리에서 계산 종료월만 앞당겨 대상 석 달이 정확히 남는 경우와 모자란 경우를 비교한다.

```python
# S1 D11 대조 시작
from collections import Counter
from contextlib import nullcontext
from copy import deepcopy
from math import isclose
from statistics import fmean
from unittest.mock import patch
from sense27 import baseline, forecast, scenarios, series, tools

doc = scenarios.load()
ids = [s["id"] for s in doc["scenarios"]]
prod, sales = series.meti("production"), series.meti("sales")
months = sorted(prod.keys() & sales.keys())
first_replay = sorted(series.imports("World"))[2]
dates = [m for m in months if m >= first_replay]
start = series.parse_ym(doc["window"]["prebuy_start"])
normal_p, normal_s = baseline.monthly("production"), baseline.monthly("sales")
lag = series.PUBLICATION_LAG["production"]
counts = Counter()
lead_error = "ScenarioError: 'lead_months' 값 4이(가) 허용 범위 0~3 밖입니다"
fields = ("window_start", "window_end", "window_index")

def edit(param, value):
    return {"param": param, "op": "set", "value": value}

def observed_conditions(cut):
    history = [m for m in months if start <= m <= cut]
    if not history:
        return None
    excess_sales = sum(sales[m] - normal_s[m[1]] for m in history)
    if excess_sales <= 0:
        return None
    share = sum(prod[m] - normal_p[m[1]] for m in history) / excess_sales
    rate = fmean(sales[m] / normal_s[m[1]] - 1 for m in history[-3:])
    edits = []
    for name, value in (("domestic_share_up", share), ("remaining_excess_rate", rate)):
        low, high = doc["parameters"][name]["range"]
        edits.append(edit(name, min(high, max(low, round(value, 3)))))
    return edits

def expected(path, order, lead):
    if path is not None and lead is not None:
        dates = [series.ym(series.shift(order, lead + i)) for i in range(3)]
        index = dict(zip(path["months"], path["index"], strict=True))
        if all(m in index for m in dates):
            return dates[0], dates[-1], fmean(index[m] for m in dates)
    return None, None, None

def check(row, wanted, case):
    actual = tuple(row[k] for k in fields)
    equal = actual == wanted if wanted[2] is None else (
        actual[:2] == wanted[:2] and actual[2] is not None
        and isclose(actual[2], wanted[2], abs_tol=1e-12, rel_tol=0))
    assert equal, (case, row["id"], actual, wanted)

for m in months:
    if m < first_replay:
        err = tools.dispatch("judge_now", {"as_of": series.ym(m), "lead_months": 2})
        assert "첫 실적월은 " + series.ym(first_replay) in err["error"], (m, err)
        counts["재생 전 실적월 거절"] += 1

# judge_now의 changes는 전 경로 공통이다. B 전용 변경은 시나리오 설정 사본에만 넣는다.
late = [edit("rebound_start", "2027-07"), edit("payback_months", 18)]
b_id = "B_fast_from_april"
b_doc = deepcopy(doc)
next(s for s in b_doc["scenarios"] if s["id"] == b_id)["params"].update({c["param"]: c["value"] for c in late})
profiles = [("기본", []), ("생산 몫", [edit("domestic_share_up", 0.10)]),
            ("초과율", [edit("remaining_excess_rate", 0.30)]), ("B 전용", [])]
for as_of in [series.ym(m) for m in dates] + [None]:
    cut = months[-1] if as_of is None else series.parse_ym(as_of)
    order = series.shift(cut, lag)
    obs = observed_conditions(cut)
    for name, common in profiles:
        paths = {sid: None if obs is None else forecast.path(
            sid, obs + common + (late if name == "B 전용" and sid == b_id else []), as_of)
            for sid in ids}
        with patch.object(scenarios, "load", return_value=b_doc) if name == "B 전용" else nullcontext():
            for band in (8, 10, 15):
                for lead in (None, 0, 1, 2, 3, 4):
                    case = (as_of, name, band, lead)
                    counts["격자 호출"] += 1
                    changes = common + [edit("band_pct", band)]
                    if lead == 4:
                        r = tools.dispatch("judge_now", dict(as_of=as_of, lead_months=lead, changes=changes))
                        assert r["error"] == lead_error, (case, r)
                        counts["4개월 거절"] += 1
                        continue
                    result = tools.judge_now(lead, as_of, changes)
                    assert result["order_month"] == series.ym(order), case
                    assert [r["id"] for r in result["scenarios"]] == ids, case
                    for row in result["scenarios"]:
                        want = expected(paths[row["id"]], order, lead)
                        check(row, want, case)
                        counts["격자 None행" if want[2] is None else "격자 수치행"] += 1

# 실제 입력 범위에서 닿지 않는 경로 끝은 계산 종료월만 메모리에서 옮겨 재현한다.
cut = dates[-1]
lead = 2
order = series.shift(cut, lag)
first_target = series.shift(order, lead)
for remaining in (-3, -2, -1, 0, 1, 2, 3):
    end = series.ym(series.shift(first_target, remaining - 1))
    short = deepcopy(doc)
    short["target"]["compute_until"] = end
    with patch.object(scenarios, "load", return_value=short):
        result = tools.judge_now(lead, series.ym(cut))
        for row in result["scenarios"]:
            path = forecast.path(row["id"], observed_conditions(cut), series.ym(cut))
            want = expected(path, order, lead)
            assert (want[2] is None) == (remaining < 3)
            check(row, want, ("경로 끝", end))
            counts["끝경계 None행" if remaining < 3 else "끝경계 수치행"] += 1

# 누락된 두 비율을 전부 사용자가 지정하면 독립 계산이 가능한지도 확인한다.
prior = series.shift(start, -1)
order = series.shift(prior, lag)
fixed = [edit("domestic_share_up", 0.10), edit("remaining_excess_rate", 0.30)]
result = tools.judge_now(2, series.ym(prior), fixed)
for row in result["scenarios"]:
    path = forecast.path(row["id"], fixed, series.ym(prior))
    check(row, expected(path, order, 2), ("관측 전 두 값 지정", prior))
    counts["관측 전 두 값 지정 수치행"] += 1
print(series.ym(dates[0]), series.ym(dates[-1]), len(dates), dict(counts))
# S1 D11 대조 끝
```

</details>

## 부록 슬라이드 내용(B1~B5)

제목·굵은 한 문장·표·하단 한 줄을 화면에 싣는다. ‘20초 노트’와 출처·재현 명령은 각 장의 발표자 노트에 둔다. 명령은 저장소 루트 기준이며 공통 실행 함수는 이 절 끝에 있다.

### B1. 왜 같은 11월 발주가 ‘앞당김’에서 ‘유지’로 바뀌나요?

**시차·시장 가정이 달라지면 생산지수가 바뀌고, 판정 폭을 넓히면 앞당김 기준선이 올라갑니다.**

| 2026년 11월 발주 · 한 번에 한 조건만 변경 | 대상 석 달 평균지수 | 앞당김 기준선 | 판정 |
|---|---|---:|---|
| 기준 · 시차 2개월, 폭 10% | 112.71 | 110 | 앞당김 |
| 발주시차 2 → 3개월 | A·C 108.89 / B 106.86 / D 108.02 | 110 | 모두 유지 |
| 판정 폭 10 → 13% | 112.71 | 113 | 유지 |
| 늘어난 판매 중 일본 내 생산 몫 14.5 → 10% | 108.76 | 110 | 유지 |
| 제조사 판매 초과율 43 → 30% | 108.86 | 110 | 유지 |

**하단** · 생산 몫과 판매 초과율은 실적으로 좁히고, 구매 담당자는 실제 시차를 입력하고 판정 폭을 정합니다.

**20초 노트** · “두 달 시차에서는 112.71이 기준선 110을 넘습니다. 폭만 13%로 넓히면 같은 지수로 유지입니다. 생산 몫을 10%로 낮추면 이번에는 지수가 108.76으로 내려가 유지입니다.”

**출처·재현** · [판정이 바뀌는 조건](#판정이-바뀌는-조건), `judge_now` · `s1_block '조건표'`

### B2. 첫 축소 발주월과 반동을 확인할 달은 어떻게 다른가요?

**두 달 먼저 발주하면 빠른 반동 경로에서만 2027년 3월부터 줄이고, 실제 반동 여부는 6월에 처음 점검합니다.**

| 시나리오 또는 확인할 실적 | 첫 축소 발주월 / 실적 확인월 |
|---|---|
| B · 4월부터 빠른 반동 | 2027년 3월 발주부터 축소 |
| A 수요 유지 · C 여름 뒤 긴 반동 · D 작은 선구매·빠른 반동 | 2027년 11월 발주까지 축소 없음 |
| 반동 가정과 처음 대조할 4월 생산 | 2027년 6월 공표 |
| A·B 생산지수가 처음 10포인트 넘게 벌어지는 6월 생산 | 2027년 8월 공표 |

**하단** · 발주시차 2개월·판정 폭 10%. 축소는 대상 석 달 평균지수가 90 이하일 때입니다.

**20초 노트** · “빠른 반동을 가정하면 3월 주문부터 줄입니다. 그때는 아직 4월 생산을 모릅니다. 6월에 4월 실적으로 가정을 처음 점검하고, 8월에는 두 경로가 10포인트 넘게 벌어지는 6월의 생산을 확인합니다.”

**출처·재현** · [판정 명세 4절](../03_아키텍처.md), `reduce_order_from`·`reduce_checked_until`·`axes`·`distinguishable_from` · `PYTHONPATH=data/sense27/src .venv/bin/python -B -m sense27.cli tool judge_now '{"as_of":"2026-09","lead_months":2}'`

### B3. 과거 발주 판정이 얼마나 맞았는지 어떻게 확인했나요?

**15% 규칙은 일곱 번 모두 ‘유지’여서 여섯 번 일치했고, 10%·15% 규칙 모두 한 번의 급증을 놓쳤습니다.**

| 과거 재생 항목 | 결과 |
|---|---|
| 발주 다음 달 생산 · 10건 | 물량가중 절대오차율(WAPE) · 조건부 8.97% / 평년 9.74% |
| 같은 실적 기준월에서 1~3개월 뒤 생산 · 30건 | WAPE · 조건부 7.25% / 평년 7.21% |
| 발주시차 2개월 · 사후 판정과 일치 | 폭 10% 5/7회 · 폭 15% 6/7회 · 매번 유지 6/7회 |
| 놓친 2026년 7~9월 평균 생산지수 | 예상 109.04 → 실제 130.20 · 차이 21.16포인트 |
| 차이의 산술 분해 | 판매 초과율 상승 13.98포인트 · 일본 내 생산 몫 상승 7.19포인트 |

**하단** · 저장본으로 재생한 30건에는 목표월이 겹칩니다. 두 기여값은 각각 반올림했습니다.

**20초 노트** · “발주 다음 달에는 조건부 전망이, 세 달을 모으면 평년이 더 정확했습니다. 15% 규칙은 매번 유지였고 여름 급증은 놓쳤습니다. 예상과 실적의 차이를 나눠 보니 판매 초과율의 기여가 더 컸습니다.”

**출처·재현** · [조건부 전망 재생](../../evals/backtest_prebuy.py), [D-02 결정 기록](../DECISIONS.md), [S2의 오차 분해와 판정 재생](digest_r2_judge.md#놓친-급증의-원인과-대안-규칙2026-11-24) · `.venv/bin/python -B data/sense27/evals/backtest_prebuy.py`와 `s2_replay`

### B4. 왜 학습 모델을 더 조정하지 않았나요?

**조정 후에도 LSTM의 21개월 오차는 계절 평균보다 7.40%포인트 컸고, 추가 개선은 새 실적으로 확인해야 합니다.**

| 생산량 물량가중 절대오차율(WAPE) | 2025.01~2026.09 · 21개월 | 2026.01~09 · 9개월 |
|---|---:|---:|
| LSTM 조정 전 | 16.43% | 19.16% |
| LSTM 조정 후 | 14.98% | 17.68% |
| 최근 최대 4개년 동월 평균 | 7.58% | 10.64% |
| 선구매 시나리오 | 비교 가능한 9개월만 재생 | 9.06% |

**하단** · 21개월은 이미 본 검증 구간이고, 그중 9개월은 2025년 9월 실적으로 11월에 전망한 한 번의 비교입니다.

**20초 노트** · “LSTM의 크기와 학습률, 최근 자료의 가중치를 바꿔 오차를 16.43%에서 14.98%로 줄였습니다. 계절 평균은 7.58%였습니다. 아홉 달 비교는 예측 시점이 한 번이어서, 추가 조정이 통할지는 새 실적으로 확인하겠습니다.”

**출처·재현** · [학습·재조정 범위와 저장 결과](../../README.md#attention-lstm과-트리-부스팅-비교), `forecast_tuning/secondary_forecasts.csv` · `SENSE27_RESULTS=../lotte-ax-kit/outputs/sense27 s1_block '부록 학습 비교'` (메인 폴더에서는 `SENSE27_RESULTS=outputs/sense27`)

### B5. 2019년 세율 인상 전후 판매와 생산은 어떻게 달라졌나요?

**2019년에는 인상 직전 석 달의 제조사 판매도 전년보다 적었고, 이어진 여섯 달의 생산 부족분은 판매 부족분의 62.46%였습니다.**

| 일본 계열 · 직전 연도 동월 대비 | 인상 직전 3개월 순증감 | 인상 뒤 처음 연속 미달한 기간과 부족분 |
|---|---:|---|
| 2019년 10월 인상 · 4.0kW 이하 실내기 생산·판매 | 판매 −225,862대 | 2019.10~2020.03 · 판매 439,207대, 생산 274,319대 부족 |
| 2019년 10월 인상 · 가정용 에어컨 국내 출하 | −220,364대 | 2019.10~2020.03 · 243,786대 부족 |
| 2014년 4월 인상 · 가정용 에어컨 국내 출하 | +409,844대 | 2014.05~12 · 1,004,562대 부족 |

**하단** · 질의응답 참고용. 세율 인상은 구매 가격을 바꾸고, 효율 기준은 사업자의 출하 제품을 구분별 평균으로 평가합니다.

**20초 노트** · “국내 출하를 보면 2014년에는 인상 직전 석 달 물량이 늘었고 2019년에는 줄었습니다. 2019년 인상 뒤 소형 실내기 생산 부족분은 판매 부족분의 62.46%였습니다. 세율 인상 사례만으로 2027년 반동의 크기나 시점을 정하기는 어렵습니다.”

**출처·재현** · [일본 경제산업성 소형 실내기 생산·판매](../../data/series/jp_ac_production_historical_meti.csv), [일본전기공업회 가정용 에어컨 국내 출하](../../data/series/jp_household_ac_shipments_monthly_industry.csv), [2019·2014년 기간과 집계 정의](#2019년2014년-세율-인상-전후) · `s1_block '표 계산'`

<details><summary>발표자용 재현 명령 준비 (저장소 루트)</summary>

```sh
s1_block() {
  sed -n "/^# S1 $1 시작$/,/^# S1 $1 끝$/p" data/sense27/docs/process/digest_r1_eng.md |
    PYTHONPATH=data/sense27/src .venv/bin/python -B -
}
s2_replay() {
  {
    awk '/^<summary>저장소 루트에서 오차 분해와 재생 표 재현/ {section=1}
         section && /^from collections import defaultdict/ {python=1}
         python && /^PY$/ {exit} python {print}' data/sense27/docs/process/digest_r2_judge.md
    cat <<'PY'
for width in (10, 15):
    base = records["기본", width]
    holds = sum(prediction == "유지" for prediction, truth, index in base)
    always_hold = sum(truth == "유지" for prediction, truth, index in base)
    print(f"폭 {width}% · 유지 판정 {holds}/{len(base)} · 매번 유지 일치 {always_hold}/{len(base)}")
PY
  } | PYTHONPATH=data/sense27/src .venv/bin/python -B -
}
```

B4는 조정 실험에 저장된 목표월별 예측과 실적으로 계산한다. 해당 기간의 선구매 예측이 전부 갖춰진 경우에만 그 모형의 WAPE를 표시한다.

```python
# S1 부록 학습 비교 시작
import os
from pathlib import Path
import pandas as pd

root = Path(os.environ.get("SENSE27_RESULTS", "outputs/sense27"))
records = pd.read_csv(root / "forecast_tuning/secondary_forecasts.csv")
for first in ("2025-01", "2026-01"):
    rows = records[records.target_month.between(first, "2026-09")]
    scores = {}
    for name in ("lstm_original", "lstm_selected", "seasonal_mean", "existing_prebuy_replay"):
        if rows[name].notna().all():
            scores[name] = 100 * (rows[name] - rows.actual).abs().sum() / rows.actual.sum()
    print(first, len(rows), {name: f"{score:.2f}%" for name, score in scores.items()})
    print("조정 LSTM과 계절 평균 WAPE 차이(%p)", f'{scores["lstm_selected"] - scores["seasonal_mean"]:.2f}')
# S1 부록 학습 비교 끝
```

</details>

## 판단 이유 독립 검토

검토 기준은 S1 작업 폴더의 `08c18bf`다. 문장 함수 구현을 열기 전에 판정 명세와 도구 출력으로 다음 다섯 설명을 기대값으로 적었다.

| 입력 | 미리 정한 기대 설명 |
|---|---|
| 시연 ① · 2026-09 실적, 시차 2개월·폭 10% | 2026-11 발주가 2027-01~03 생산에 대응한다. 네 경로의 112.7이 110 이상이므로 앞당긴다. 2027-06에는 4월 실적으로 반동 가정을 처음 점검하고, 2027-08에는 경로 간격이 10포인트를 처음 넘는 6월 실적을 확인한다. |
| 시연 ② · 폭만 15% | 같은 112.7이 85와 115 사이여서 유지한다. 계산한 생산 경로에서는 어느 쌍의 월별 간격도 15포인트를 넘지 않는다. 4월 실적 공개 일정은 같다. |
| 시차 3개월·폭 8% | 2027-02~04 생산을 보므로 반동 첫 달이 포함된다. A·C 108.9와 D 108.0은 기준선 108 이상으로 앞당김, B 106.9는 유지다. 현재 관측값을 공유해도 미래의 행동은 갈린다. |
| 2025-08 실적·시차 2개월 | 선구매 구간이 시작되기 전이어서 생산 몫과 판매 초과율 관측이 없다. 판정을 보류하고 빠진 조건을 설명한다. |
| 축소를 내는 공통 가정 · 시차 3개월·폭 5% | 남은 판매 초과율 0, 선구매 비율 1, 반동 시작 2027-04, 반납 6개월, 줄 때 일본 내 생산 몫 0.5를 적용한다. 2027-02~04 지수 89.1은 축소선 95 이하이므로 네 경로 모두 축소다. 이 결론은 사용자 가정에 달려 있다. |

| 경우 | 실제 판단 이유와 독립 대조 결과 |
|---|---|
| 시연 ① | 일치. 2027-01~03 평균 112.7, 기준선 110, 네 경로 모두 앞당김. B의 첫 축소 발주는 2027-03이고 나머지 세 경로는 2027-11 발주까지 축소가 없다. |
| 시연 ② | 일치. 같은 112.7이 85와 115 사이여서 유지다. 네 경로 모두 2027-11 발주까지 축소가 없다. |
| 시차 3개월·폭 8% | 일치. A·C 108.9와 D 108.02는 앞당김, B 106.9는 유지다. D는 한 자리로 반올림하면 기대표의 108.0이 된다. 실제 문장은 둘째 자리까지 보여 원값이 108을 웃돈다는 점을 보존한다. |
| 2025-08 | 일치. 평균지수와 행동을 제시하지 않고 보류한다. 다음 판정에 필요한 시장 초과율과 일본 내 생산 몫을 모두 명시한다. |
| 축소 가정 | 판정·발주월 일치. 네 경로 모두 89.1이 95 이하라 2026-11 발주부터 축소다. 판단 이유에는 적용값과 관측 기준값이 다르다고 나온다. 어떤 사용자 가정이 결론을 바꿨는지는 아래 대화에서 따로 점검했다. |

**숫자와 연월.** 2025-08~2026-09의 기준월 14개 × 시차 5가지(미입력·0·1·2·3개월) × 폭 4가지(5·8·10·15%) × 가정 3가지(기본, 생산 몫 0.10과 판매 초과율 0.30, 위 축소 가정)를 대조했다. 총 840건 중 보류 200, 앞당김 132, 유지 504, 갈림 1, 축소 3이었다. 문장에 표시된 숫자·연월을 판정 결과 필드와 맞춰 보고, 생산·판매 원자료에서 관측값을 다시 구해 `forecast.path`의 석 달 평균, 첫 축소 발주월, 경로 차이가 폭을 처음 넘는 달을 각각 계산했다. 계산 가능한 시나리오 행 2,560개와 경로 쌍 3,840개의 대조에서 불일치는 0건이었다.

**6월과 8월에 확인할 수 있는 것.** 현재 네 경로는 판매 초과율 43.0%와 늘 때 일본 내 생산 몫 14.5%를 함께 적용한다. 이 두 관측값만으로 어느 반동 가정이 맞는지는 가려지지 않는다. 기본 경로가 처음 벌어지는 2027-04 생산은 공표 시차 두 달을 적용하면 2027-06에 처음 대조할 수 있다. 경로 간 전망지수 차이가 기본 폭 10포인트를 처음 넘는 생산월은 2027-06이다. A–B와 B–C가 각각 11.88포인트 벌어지며 그 달의 실적은 2027-08에 확인할 수 있다. 2026-10~2028-03 생산 경로 전체에서 가장 큰 차이도 13.12포인트여서 폭 15%를 넘는 쌍은 없다. 네 경로의 반동 시작 가정을 모두 7월로 늦추면 경로가 처음 벌어지는 달은 7월이고 10포인트를 넘는 첫 실적의 공표월도 9월로 이동한다. 이때도 도구의 6월은 4월 실적으로 가정 점검을 시작할 수 있는 달이다. 반동을 확인했다는 뜻으로 읽으면 안 된다.

**사용자 가정이 결론을 바꿀 때.** 시차 3개월·폭 8%에서 기본값은 갈림이다. 같은 대화에서 선구매 비율을 0%로 두면 B도 106.9에서 108.9로 올라 네 경로 모두 앞당김이 된다. ‘왜 앞당김인가요?’에 대한 전체 답변에는 변경한 가정이 표시된다. ‘판단 이유’ 문단만 읽으면 두 관측값이 같다는 설명만으로는 B가 바뀐 이유를 알기 어렵다. 사용자 변경이 결과에 표시된 경우 “사용자가 정한 선구매 비율을 적용한 조건부 판정입니다”를 덧붙이는 것이 좋다. `decision.basis`가 이미 변경된 가정의 이름을 반환한다.

검토 시점의 `tests/test_judgment_reason.py`는 13개 모두 통과했다. 같은 HEAD에서 `make sense-check`는 일반 테스트 647개 통과·17개 실패, 계약 테스트 41개 제외였다. 실패는 모의 Claude 대화·도구 호출 및 보고서 적용 조건 검사에서 발생했다.

재현은 저장소 루트에서 실행한다. 첫 명령은 사용자 가정 변경 전후와 이유를 한 대화에서 보여 준다. 아래 계산은 생산월과 최대 경로 간격을 직접 출력한다.

```bash
PYTHONPATH=data/sense27/src .venv/bin/python -B -m sense27.cli chat \
  '발주시차 3개월, 판정 폭 8%로 지금 발주는?' \
  '선구매 비율을 0%로 바꾸면 지금 발주는?' '왜 앞당김인가요?'
(cd data/sense27 && ../../.venv/bin/python -B -m pytest -q tests/test_judgment_reason.py)
PYTHONPATH=data/sense27/src .venv/bin/python -B - <<'PY'
from itertools import combinations
from sense27 import forecast, scenarios

for changes in ([], [dict(param="rebound_start", op="set", value="2027-07")]):
    paths = [forecast.path(s["id"], changes, as_of="2026-09") for s in scenarios.load()["scenarios"]]
    gaps = []
    for i, month in enumerate(paths[0]["months"]):
        gap = max(abs(a["index"][i] - b["index"][i]) for a, b in combinations(paths, 2))
        gaps.append((gap, month))
    print("최대 격차와 생산월", max(gaps))
    for width in (0, 8, 10, 15):
        print(width, next(((m, v) for v, m in gaps if v > width), None))
PY
```

## 발표 논리 반박 검토

2026-11-24 검토본은 S6 본 발표 8쪽과 발표자 노트, S4 부록 14쪽(차례 포함), 사용자의 「SENSE-27 주제 총정리」다. 본 발표·노트는 23:06 수정본, 부록은 23:00 판본까지 대조했다. 아래의 ‘앞당김’은 구매팀이 고객 주문과 조달 조건을 먼저 확인할 신호로 쓴다. 추가 주문량과 회사의 금전적 효과는 별도 확인 사항이다.

### 여덟 장이 답하는 질문과 다음 장으로 넘어가는 근거

| 장 | 왜 → 답 → 근거 | 다음 장에 넘길 때 지킬 뜻 |
|---|---|---|
| 1 | 왜 선구매를 묻나 → 같은 올해 출하라도 내년 교체분을 당겼다면 재고 위험이 달라진다 → 신규 설치와 교체 앞당김 두 가구 예시 | 두 가구는 가능한 설명이다. 2027회계연도는 사업자의 효율 평가 목표이며 선구매 발생이나 4월 반동을 입증하지 않는다. |
| 2 | 왜 일본 에어컨인가 → ABS 적용처이고 수요 변화를 월별 생산까지 추적할 수 있다 → 롯데의 내외장재 용도와 일본 출하·생산·수입 통계 | 출하는 수입품을 포함하고 생산은 일본 내 4.0kW 이하 분리형 실내기다. 두 증가율의 차이로 수입 몫을 구하거나 일본 생산을 롯데 수주량으로 읽을 수 없다. |
| 3 | 왜 시나리오인가 → 반동과 일본 내 생산 몫을 바꿔 발주 시점을 다시 계산할 수 있다 → 같은 예측 시점의 9개월 오차 비교와 네 월별 경로 | 한 시점의 오차 순위로 모형을 확정할 수 없다. 계절 평균의 1~3월 지수 99.8도 함께 제시한다. 3장의 ‘반동 없음’과 5장의 ‘수요 유지’는 같은 A 경로이며, 4월 이후에는 평년으로 돌아가 반동으로 인한 부족분이 없다. |
| 4 | 왜 에이전트인가 → 구매팀이 자연어로 조건을 바꾸고 판정 근거를 다시 열어볼 수 있다 → 규칙이 조건을 읽고, Claude가 조회할 도구를 고르며, 도구 반환값으로 답과 보고서를 만든다 | 5장의 정형 질문은 규칙만으로도 답할 수 있다. 시연은 재계산과 출처 추적을 보여 준다. Claude의 추가 역할은 4장 노트와 부록 A1의 열린 질문 사례에서 보인다. |
| 5 | 왜 지금 앞당기나 → 두 달 뒤부터 석 달의 지수가 구매 기준선을 넘는다 → 같은 112.7이 폭 10%에서 앞당김, 폭 15%에서 유지 | ‘조건’에는 구매팀의 기준선과 미래의 시장 가정이 모두 있다. 폭을 바꾼 시연만으로 전망의 불확실성까지 보이지는 않는다. |
| 6 | 왜 구매 검토에 쓰나 → 과거에 작동한 범위와 실패한 구간을 안 채로 쓸 수 있다 → 월별 생산 오차와 7개 기준월의 사후 판정 대조 | ‘과거 발주 재생’은 당시 자료 범위로 계산한 공급 준비 신호를 나중 생산과 대조한 것이다. 고객의 실제 주문 적중이나 비용 절감은 검증 밖이다. |
| 7 | 왜 작성자와 검증자를 나눴나 → 원자료와 도구를 다른 팀원이 다시 읽으면 오류를 드러낼 수 있다 → 재고 +36%를 판매 대비 1.14개월분으로 다시 보고, 시차 오독·채점기 헛통과도 재현했다 | 6장의 전망 오차와 7장의 답변 수치 재현은 다른 검사다. 특히 부록 A4의 ‘인용 수치 오류 0건’은 검사한 답변 필드에만 해당한다. |
| 8 | 왜 롯데에 의미가 있나 → SCM은 일본 내 생산분의 준비 시점을 검토하고 영업은 중국 조립분의 구매자를 좁힌다 → 한 제품 사용량 환산, 완제품 원산지, 광저우 조립·조달 거점 | ‘일본향’이 가리키는 것이 완제품의 최종 시장인지 수지의 배송지인지 밝힌다. 일본 생산 연동 약 182톤과 중국 영업 후보를 더해 롯데 수주량으로 제시할 근거는 없다. |

자료를 넘길 때 이름도 맞춘다. 3장의 ‘최근 동월 평균’은 예측 당시 이용할 수 있는 최근 최대 4개년이고, 6장의 ‘평년’은 2021~2024년 동월 평균이다. 5장의 첫 두 반대 카드는 같은 기사에서 서로 다른 주장을 뽑았으므로 독립된 두 출처로 셀 수 없다. 7장의 ‘현재 테스트 608개’와 부록 A4의 ‘일반 590개·계약 41개’는 판본이 다르므로 S6·S4가 발표 기준을 맞추는 편이 좋다. 어느 건수도 향후 급증의 적중률을 재지는 않는다.

### 멘토의 일곱 반박

| 반박 | 현재 답이 있는 곳 · 충분한가 | 30초 안에 말할 답 | 화면·대본에서 바꿀 한 문장 |
|---|---|---|---|
| ① 112.7이 110을 2.7포인트 넘었는데 오차가 8.97%라면, ‘앞당김’을 믿을 만한가? | 5장·C1은 기준선, 6장·B3은 오차, B1은 민감도를 보인다. **연결 보완.** 현재 답에는 두 수치의 분모와 기간 차이가 빠져 있다. | “맞을 확률은 모릅니다. 8.97%는 과거 발주 다음 달 생산량 10건에서 절대오차 합을 실제 생산량 합으로 나눈 값입니다. 지금 석 달 평균지수에 붙일 오차범위는 구하지 않았습니다. 같은 폭 10%에서 늘어난 판매 중 일본 생산 몫만 14.5%에서 10%로 낮추면 112.71이 108.76이 되어 유지입니다.” | 5장 끝에 “같은 기준선 110에서도 일본 내 생산 몫을 14.5%에서 10%로 두면 지수는 108.76이 되어 공급 준비를 유지합니다.” |
| ② 1~3월 값이 모두 같으면 네 시나리오가 지금 발주에 무슨 도움이 되나? | 3장 그래프·5장 표, 3장 예상 질문 ‘모두 7~9월 급증을 낮게 봤는데’, B1·B2. **자료 충분, 한 문장 연결.** | “지금 네 경로는 최근 판매 초과율과 일본 생산 몫을 그대로 쓰므로 같은 112.7을 냅니다. 네 표가 독립적인 지지표를 뜻하지는 않습니다. 차이는 언제 추가 준비를 줄일지에 있습니다. 시차 두 달·폭 10%에서 빠른 반동이면 3월 발주부터, 그 반동을 7월로 미루면 5월 발주부터 축소입니다.” | 3장 끝에 “오늘의 앞당김은 네 경로가 공유한 가정에서 나오고, 언제 줄일지는 반동 경로에 따라 달라집니다.” |
| ③ 유일한 급증을 놓친 규칙을 왜 믿나? | 6장 본문·예상 질문과 B3. **실패 공개는 충분, 구매 용도 보완.** | “급증을 잡는 능력은 입증하지 못했습니다. 7~9월은 예상 109.04, 실제 130.20이었고 두 폭 모두 유지였습니다. 일곱 번 매번 유지해도 여섯 번 맞습니다. 이 판정으로 구매 주문을 확정하면 안 됩니다. 고객 생산계획과 발주 잔량을 먼저 대조하고, 새 실적이 들어오면 다시 계산하는 데 씁니다.” | 6장 첫 문장을 “당시 낼 수 있었던 준비 신호를 이후 생산과 대조해, 단독으로 쓰면 놓치는 경우를 확인했습니다”로 쓴다. |
| ④ 사람이 시차와 폭을 정하면 에이전트가 한 일은 뭔가? | 4장·5장 직전 판정 비교·8장, A2·B1. **충분.** 사람이 주는 값과 그 뒤의 작업을 한 호흡에 말한다. | “담당자는 실제 조달기간을 입력하고 재고비와 결품비를 고려해 폭을 정합니다. 에이전트는 그 시차를 대상 생산월로 옮기고, 직전 조건을 기억해 네 경로를 재계산하고, 어느 조건 때문에 판정이 바뀌었는지 표와 출처로 남깁니다. 회사 비용을 모르는 상태에서 최적의 폭이나 절감액을 제시할 수는 없습니다.” | 4장에 “담당자가 두 달을 입력하면 에이전트는 11월 발주를 1~3월 생산에 연결하고, 다음 질문에서 폭만 바꿔 비교합니다.” |
| ⑤ 일본 내 생산을 본다면서 왜 중국 공장을 영업 기회로 제시하나? | 2장·8장, 8장 예상 질문 ‘이미 팔고 있다면’·‘일본으로 생산을 옮기면’, C2. **근거 충분, 두 모집단을 잇는 문장 보완.** | “같은 일본 소비시장에도 조립지가 다릅니다. 일본 생산분은 SCM이 준비 시점을 계산했습니다. 중국산 완제품 수입 증가는 영업이 구매자를 찾을 단서입니다. 광저우 공장에 문의할 곳은 확인했습니다. 내년에도 남을 일본향 기종, 실제 수지 발주자와 승인 등급, 롯데 납품 여부는 아직 확인해야 합니다.” | 8장 두 열 위에 “일본 생산분은 준비 시점을 계산했고, 수입 완제품은 조립지에서 누가 수지를 사는지 확인할 후보로 남겼습니다.” |
| ⑥ 일본 직행이 한국 ABS 수출의 1.77%인데 왜 여기에 투자하나? | 1장·8장 예상 질문, 2장·D2의 월별 통계. **선정 이유는 충분, 경제성은 미확인.** | “1.77%의 분모는 2025년 한국 전체 ABS 수출입니다. 이 표로 롯데의 시장 규모나 수익 순위는 알 수 없습니다. 일본은 효율 기준의 목표연도가 과제와 맞고 ABS 적용처가 확인되며, 판매가 늘 때 국내 생산과 수입 중 어디가 움직였는지 매달 점검할 수 있어 첫 검증 대상으로 골랐습니다. 확대 투자는 고객 물량과 마진을 확인한 뒤 판단할 일입니다.” | 1장에 “일본을 첫 사례로 고른 기준은 2027년 구매 질문을 매달 실적으로 검증할 수 있느냐였습니다.” |
| ⑦ 규칙만으로 세 질문에 답할 수 있으면 Claude가 왜 필요한가? | 4장 예상 질문 ①~③·A1·A3. **설계 근거 충분, 성능 주장의 범위 명시.** | “시연 세 질문에는 규칙만으로도 같은 답이 나옵니다. Claude가 맡는 일은 표현이 정형화되지 않은 질문에서 조회 순서를 고르는 것입니다. ‘여기에서 무엇이 보입니까?’라는 질문에 모의 Claude가 시장 신호와 시나리오를 조회한 뒤 근거 카드를 열도록 연결한 것은 확인했습니다. 일반 질문의 정답률 향상과 작은 모델 대비 우위는 측정하지 않았습니다.” | 4장에 “정형 질문은 규칙이 바로 계산하고, 열린 질문에서는 Claude가 다음에 확인할 자료를 고릅니다.” |

### 첫 반박을 재현하는 법

검토 조건은 2026-09 실적, 2026-11 발주, 시차 2개월이다. 아래 네 행은 모두 2027-01~03을 대상으로 한 `judge_now` 결과다. 시장 가정을 바꾸는 행에서는 판정 폭을, 폭을 바꾸는 행에서는 시장 가정을 고정했다.

| 한 번에 바꾼 조건 | 평균지수 | 앞당김 기준선 | 판정 |
|---|---:|---:|---|
| 기본 · 누적 생산 몫 14.5% | 112.71 | 110 | 앞당김 |
| 생산 몫 10% | 108.76 | 110 | 유지 |
| 생산 몫에 관측 구간 첫 11개월의 9.1%를 적용 | 107.97 | 110 | 유지 |
| 폭만 15%로 변경 | 112.71 | 115 | 유지 |

9.1%는 2025-09~2026-07 실적에서 관측한 다른 기간의 값이며 미래 하한은 추정하지 않았다. 과거에는 폭 10%에서 예상 110.39·실제 109.37로 헛앞당김도 있었다. 이 사례는 경계 가까이에서 행동이 달라질 수 있음을 보여 준다. 현재 판정의 오판 확률이나 석 달 평균지수의 예측구간은 이 자료로 정할 수 없다.

저장소 루트에서 실행한다. 일곱 기준월의 사후 판정과 분모는 [재생 기록](digest_r2_judge.md#일곱-실적-기준월의-예상과-실제-판정), 직접 수출의 분모와 완제품 원산지는 근거 E-JP-018·010, 판정·조회 역할은 4장 노트와 아래 모의 대화 테스트에서 대조했다.

```bash
.venv/bin/python -B data/sense27/evals/backtest_prebuy.py
PYTHONPATH=data/sense27/src .venv/bin/python -B - <<'PY'
from sense27.tools import judge_now, observed_signals
cut = "2026-09"
early = observed_signals(as_of=cut)["excess"]["domestic_share_before_last2"]
for changes in ({}, {"domestic_share_up": 0.10}, {"domestic_share_up": early},
                {"band_pct": 15}, {"rebound_start": "2027-07"}):
    result = judge_now(2, cut, [dict(param=k, op="set", value=v) for k, v in changes.items()])
    row = result["scenarios"][0]
    print(changes, row["window_start"], row["window_end"], f'{row["window_index"]:.2f}',
          row["advance_threshold"], result["decision"]["now"],
          [(s["id"], s["reduce_order_from"]) for s in result["scenarios"]])
PY
(cd data/sense27 && ../../.venv/bin/python -B -m pytest -q tests/test_agent_judgment_followups.py::test_claude_returns_all_tool_results_across_message_rounds)
```

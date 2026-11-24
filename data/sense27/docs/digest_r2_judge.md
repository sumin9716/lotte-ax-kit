# 공급 판단과 과거 시점 재생 검증

2026년 11월 24일, 같은 전망 엔진에 두 독립 판정 후보를 연결했다. 두 후보 모두 판정 계약 14개를 통과했다. 별도 검증자가 여덟 실적 기준월, 다섯 발주시차 입력, 열 가지 가정 조합을 대조했다.

| 검증 | 관측 결과 |
|---|---|
| 400개 입력 | 두 후보가 모두 결과를 낸 350건에서 현재 판정·판정 구간 지수·최초 축소 발주월이 일치했다. 45건은 한 후보만 응답했고 5건은 양쪽 모두 오류였다. |
| 과거 자료 부족 | 관측 축이 없으면 판단을 보류하고 필요한 정보를 알린다. 일부 후보는 최신 가정을 과거에 넣어 구분 시점을 계산했다. 통합본은 과거에 확인할 수 있는 실적과 출처를 반환한다. |
| 조건부 판정 | 사용자가 관측값과 다른 조건을 지정하면 변경된 조건으로 계산하고 결과에 조건부 판정임을 표시한다. 관측과의 일치 여부도 별도로 표시한다. |
| 경계 | 발주시차 2개월일 때 기본 판정 구간 지수는 112.705154…다. 반올림 전 값을 경계에 대조한다. 판정 폭 10%에서 앞당김, 15%에서 유지다. |
| 날짜와 입력 | 7월 실적은 추정 공표 시차를 거쳐 9월 발주 판단에 사용한다. 귀속월과 발주월을 반환한다. 잘못된 월 형식과 비유한 수는 입력 오류로 처리한다. |

2026년 9월까지의 생산 관측으로 11월 발주를 판단한다. 시차를 두 달로 준 예시의 판단 대상은 2027년 1~3월 생산이다. 2027년 4월 생산이 공개될 것으로 보는 6월부터 반동 가정을 점검할 수 있다. 기본 판정 폭에서 수요 유지·빠른 반동 경로가 처음 10포인트를 넘겨 벌어지는 시점은 6월 생산이고, 추정 공표월은 8월이다. 저장된 원자료를 귀속월로 잘라 과거를 재생하므로 통계의 추후 개정 가능성이 남는다.

## G1에서 판정 폭을 고를 때

2026년 11월 발주 예시에서 판정을 바꾸는 관측값은 **늘어난 제조사 판매량 가운데 일본 내 생산이 맡은 몫**이다. 실적은 2026년 9월까지, 사용자가 준 발주시차는 2개월이다. 최근 세 달의 제조사 판매 초과율 43.0%가 이어진다고 두고, 생산 몫에 과거 구간별 관측값을 적용했다. 지수 100은 2021~2024년 같은 달 평균 생산량이다. [경제산업성 생산동태통계](https://www.meti.go.jp/statistics/tyo/seidou/result/ichiran/08_seidou.html) · [프로젝트 근거 카드 E-JP-008·009](../data/evidence/japan_rac.jsonl)

| 생산 몫을 관측한 구간 | 적용한 몫 | 2027년 1~3월 평균 생산지수 | 폭 10% | 폭 15% |
|---|---:|---:|---|---|
| 2025년 9월~2026년 7월 | 9.1% | 107.97 | 유지 | 유지 |
| 2025년 9월~2026년 9월 전체 | 14.5% | 112.71 | 앞당김 | 유지 |
| 2026년 8~9월 | 32.8% | 128.74 | 앞당김 | 앞당김 |

이 조건에서 ‘앞당김’으로 바뀌는 생산 몫은 폭 10%에서 약 11.41%, 폭 15%에서 약 17.12%다. 최근 두 달의 높은 몫이 이어질지는 별도 가정이다. 다음 통계 공표 때 판매 초과율과 일본 내 생산 몫을 함께 다시 계산한다.

**과거 판정은 얼마나 맞았나?** 2025년 9월~2026년 3월의 실적 기준월 7개를 각각 재생했다. 각 발주월은 실적 기준월보다 두 달 뒤, 생산 대상은 발주월에서 두 달 뒤부터 연속 세 달이다. 사후 판정에도 실제 월별 생산지수의 산술평균과 같은 기준(100+폭 이상 앞당김, 100−폭 이하 축소, 그 사이 유지)을 적용했다.

| 판정 폭 | 사전 판정과 사후 생산 판정 일치 | 매번 유지했을 때 | 판매 초과율 관측이 세 달 모두 있는 기준월 |
|---|---:|---:|---:|
| 10% | 5/7 | 6/7 | 4/5 |
| 15% | 6/7 | 6/7 | 4/5 |

15% 규칙은 일곱 번 모두 유지를 냈다. 두 규칙 모두 2026년 7~9월 생산지수 130.20의 급증을 앞서 잡지 못했다. 목표 구간은 한 달씩 옮겨 두 달이 겹치고, 통계 정정치가 포함될 수 있다. 실제 발주·결품·과잉재고 비용이 없어 이 일치율만으로 최적 폭을 정할 수 없다.

<details>
<summary>저장소 루트에서 두 표 재현</summary>

```bash
PYTHONPATH=data/sense27/src .venv/bin/python - <<'PY'
from statistics import mean
from sense27 import baseline, judge, series

bands = (10, 15)
latest = '2026-09'
signals = judge.now(2, latest)['observed']['excess']
for field in ('domestic_share_before_last2', 'domestic_share', 'domestic_share_last2'):
    for band in bands:
        changes = [{'param': 'domestic_share_up', 'value': signals[field]}, {'param': 'band_pct', 'value': band}]
        r = judge.now(2, latest, changes)
        print(signals[field], band, round(r['scenarios'][0]['window_index'], 2), r['decision']['now'])

production = series.meti('production', as_of=series.parse_ym(latest))
normal = baseline.monthly('production')
for band in bands:
    records = []
    for origin in series.month_range((2025, 9), (2026, 3)):
        result = judge.now(2, series.ym(origin), [{'param': 'band_pct', 'value': band}])
        order = series.parse_ym(result['order_month'])
        months = [series.shift(order, offset) for offset in (2, 3, 4)]
        realized = mean(100 * production[m] / normal[m[1]] for m in months)
        actual = '앞당김' if realized >= 100 + band else '축소' if realized <= 100 - band else '유지'
        window = result['observed']['excess']['sales_excess_rate_by_month']
        records.append((result['decision']['now'] == actual, actual == '유지', len(window)))
    print(band, sum(hit for hit, _, _ in records), sum(hold for _, hold, _ in records), len(records))
    full = [hit for hit, _, size in records if size == 3]
    print('세 달 관측', sum(full), len(full))
PY
```

</details>

## 2026년 11월 발주의 판정 기준과 발주시차

2026년 9월 생산 실적에 공표 시차 두 달을 더하면 발주월은 2026년 11월이다. 사용자가 발주시차를 두 달로 주면 그 발주가 쓰일 2027년 1~3월의 월별 생산지수를 산술평균한다. 네 시나리오의 평균지수 원값은 모두 **112.70515404557845**다. 기본 폭 10%에서는 110 이상이므로 **앞당김**, 폭 15%에서는 115에 못 미치고 85를 웃돌아 **유지**다.

`judge.now()`는 `scenarios`의 각 행에 아래 값을 반환한다. 판정에 사용한 기준선을 그대로 반환하므로 화면에서도 해당 행의 값을 읽을 수 있다. 발주시차를 주지 않아 `action_now`가 `None`인 경우에도 세 값은 채워진다. [판정 코드와 반환 명세](../src/sense27/judge.py)

| 반환 키 | 정의 | 기본 폭 | 15%로 변경 |
|---|---|---:|---:|
| `band_pct` | 조건 변경까지 반영해 이 시나리오에 실제 적용한 판정 폭(%) | 10 | 15 |
| `advance_threshold` | 평년 지수 100에 폭을 더한 값. 반올림 전 평균이 이 값 이상이면 앞당김 | 110 | 115 |
| `reduce_threshold` | 평년 지수 100에서 폭을 뺀 값. 반올림 전 평균이 이 값 이하이면 축소 | 90 | 85 |

**판정이 바뀌는 폭은 약 12.7%다.** 도구 원값에서 100을 뺀 경계는 12.705154045578453%다. 폭이 경계와 정확히 같으면 앞당기고, 더 넓으면 유지한다. 따라서 **12.70%는 앞당김, 12.71%는 유지**이고, 정수 폭에서는 **13%부터 유지**다.

| 발주시차 | 목표 생산월 | A 수요 유지 | B 4월 빠른 반동 | C 여름 뒤 긴 반동 | D 작은 선구매·빠른 반동 | 폭 10% 판정 | 폭 15% 판정 |
|---|---|---:|---:|---:|---:|---|---|
| 1개월 | 2026-12~2027-02 | 111.87 | 111.87 | 111.87 | 111.87 | 모두 앞당김 | 모두 유지 |
| 2개월 | 2027-01~2027-03 | 112.71 | 112.71 | 112.71 | 112.71 | 모두 앞당김 | 모두 유지 |
| 3개월 | 2027-02~2027-04 | 108.89 | 106.86 | 108.89 | 108.02 | 모두 유지 | 모두 유지 |

시차가 세 달이면 반동을 가정한 4월이 평균에 들어간다. 네 경로의 지수는 달라져도 어느 쪽도 앞당김선이나 축소선에 닿지 않는다. 표는 소수 둘째 자리까지 표시했다.

## 일곱 실적 기준월의 예상과 실제 판정

각 기준월까지의 관측으로 당시 발주를 판단하고, 같은 목표 석 달의 실제 생산지수를 나중에 계산해 대조했다. 예상 지수는 두 폭과 네 시나리오에서 같았다. 실제 지수는 월별 생산량을 2021~2024년 같은 달 평균으로 나눈 뒤 100을 곱해 구하고, 세 달을 산술평균했다. 각 폭의 기준선을 실제 지수에 적용한 결과가 일곱 구간 모두 같아서 사후 판정은 한 열에 표시했다.

| 실적 기준월 | 목표 생산월 | 예상 지수 | 10% 판정 | 15% 판정 | 실제 지수 | 사후 판정 | 10% 일치 | 15% 일치 |
|---|---|---:|---|---|---:|---|---|---|
| 2025-09 | 2026-01~2026-03 | 108.28 | 유지 | 유지 | 109.19 | 유지 | 예 | 예 |
| 2025-10 | 2026-02~2026-04 | 110.39 | 앞당김 | 유지 | 109.37 | 유지 | 아니요 | 예 |
| 2025-11 | 2026-03~2026-05 | 107.17 | 유지 | 유지 | 106.44 | 유지 | 예 | 예 |
| 2025-12 | 2026-04~2026-06 | 106.50 | 유지 | 유지 | 100.20 | 유지 | 예 | 예 |
| 2026-01 | 2026-05~2026-07 | 107.09 | 유지 | 유지 | 99.68 | 유지 | 예 | 예 |
| 2026-02 | 2026-06~2026-08 | 107.48 | 유지 | 유지 | 107.06 | 유지 | 예 | 예 |
| 2026-03 | 2026-07~2026-09 | 109.04 | 유지 | 유지 | 130.20 | 앞당김 | 아니요 | 아니요 |

10%는 **5/7**, 15%는 **6/7** 일치했다. 차이는 **2025년 10월 기준월의 헛앞당김 한 건**이다. 15%는 일곱 번 모두 유지했고, **2026년 3월 기준월에는 두 규칙 모두 7~9월 생산 급증을 놓쳤다.** 앞선 두 기준월에는 판매 초과율을 각각 한 달, 두 달만 관측했다. 세 달 관측을 갖춘 2025년 11월~2026년 3월의 다섯 기준월로 좁히면 두 규칙 모두 **4/5**다.

인접한 목표 구간은 두 달씩 겹친다. 재생에 쓴 통계는 저장한 판본이므로 실제 지수에 공표 이후의 정정분이 포함될 수 있다. 이 표본에서 10%가 15%보다 나았던 기준월은 없었다. 운영 폭을 정하려면 롯데의 실제 발주시차로 목표 구간을 정하고, 조기 조달의 재고 보유비와 늦은 조달의 결품 비용을 비교해야 한다. [결정 기록 D-01](DECISIONS.md)

<details>
<summary>저장소 루트에서 기준선·경계 폭·시차별 결과와 기준월별 표를 재현하는 명령</summary>

```bash
PYTHONPATH=data/sense27/src .venv/bin/python -B - <<'PY'
from statistics import mean
from sense27 import baseline, series, tools

latest = "2026-09"

def judgment(lead, band=None, origin=latest):
    changes = [] if band is None else [{"param": "band_pct", "value": band}]
    return tools.judge_now(lead_months=lead, as_of=origin, changes=changes)

def target_months(result):
    order = series.parse_ym(result["order_month"])
    lead = result["lead_months"]
    return [series.shift(order, lead + offset) for offset in range(3)]

current = judgment(2)
index = current["scenarios"][0]["window_index"]
edge = index - 100
print("평균지수와 경계 폭", index, edge)
for width in (12.70, edge, 12.71, 12, 13):
    print("경계 확인", width, judgment(2, width)["decision"]["now"])
for lead in (1, 2, 3):
    for override in (None, 15):
        result = judgment(lead, override)
        months = target_months(result)
        for row in result["scenarios"]:
            print(result["order_month"], lead, series.ym(months[0]), series.ym(months[-1]),
                  row["id"], row["band_pct"], row["advance_threshold"], row["reduce_threshold"],
                  f'{row["window_index"]:.2f}', row["action_now"])
pending = judgment(None)["scenarios"][0]
print("시차 미입력", {k: pending[k] for k in ("band_pct", "advance_threshold", "reduce_threshold", "action_now")})

production = series.meti("production", as_of=series.parse_ym(latest))
normal = baseline.monthly("production")
for origin in series.month_range((2025, 9), (2026, 3)):
    results = [judgment(2, band, series.ym(origin)) for band in (None, 15)]
    months = target_months(results[0])
    realized = mean(100 * production[m] / normal[m[1]] for m in months)
    indices = {row["window_index"] for r in results for row in r["scenarios"]}
    assert len(indices) == 1
    observations = len(results[0]["observed"]["excess"]["sales_excess_rate_by_month"])
    print(series.ym(origin), series.ym(months[0]), series.ym(months[-1]),
          f"{indices.pop():.2f}", f"{realized:.2f}", observations, end=" ")
    for r in results:
        row = r["scenarios"][0]
        actual = ("앞당김" if realized >= row["advance_threshold"] else
                  "축소" if realized <= row["reduce_threshold"] else "유지")
        predicted = r["decision"]["now"]
        print((row["band_pct"], predicted, actual, predicted == actual), end=" ")
    print()
PY
```

</details>

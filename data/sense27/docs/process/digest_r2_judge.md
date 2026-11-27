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

2026년 11월 발주 예시에서 판정을 바꾸는 관측값은 **늘어난 제조사 판매량 가운데 일본 내 생산이 맡은 몫**이다. 실적은 2026년 9월까지, 사용자가 준 발주시차는 2개월이다. 최근 세 달의 제조사 판매 초과율 43.0%가 이어진다고 두고, 생산 몫에 과거 구간별 관측값을 적용했다. 지수 100은 2021~2024년 같은 달 평균 생산량이다. [경제산업성 생산동태통계](https://www.meti.go.jp/statistics/tyo/seidou/result/ichiran/08_seidou.html) · [프로젝트 근거 카드 E-JP-008·009](../../data/evidence/japan_rac.jsonl)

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

`judge.now()`는 `scenarios`의 각 행에 아래 값을 반환한다. 판정에 사용한 기준선을 그대로 반환하므로 화면에서도 해당 행의 값을 읽을 수 있다. 발주시차를 주지 않아 `action_now`가 `None`인 경우에도 세 값은 채워진다. [판정 코드와 반환 명세](../../src/sense27/judge.py)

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

인접한 목표 구간은 두 달씩 겹친다. 재생에 쓴 통계는 저장한 판본이므로 실제 지수에 공표 이후의 정정분이 포함될 수 있다. 이 표본에서 10%가 15%보다 나았던 기준월은 없었다. 운영 폭을 정하려면 롯데의 실제 발주시차로 목표 구간을 정하고, 조기 조달의 재고 보유비와 늦은 조달의 결품 비용을 비교해야 한다. [결정 기록 D-01](../DECISIONS.md)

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

## 놓친 급증의 원인과 대안 규칙(2026-11-24)

2026년 3월까지의 실적으로 5월 발주를 판단하면, 발주시차 두 달에서 목표는 7~9월 생산이다. 기본 규칙은 생산지수 **109.04**를 예상해 10%와 15% 폭에서 모두 유지를 택했다. 실제 지수는 **130.20**이었다. 3월에 관측된 판매 초과율보다 여름의 판매 초과율이 높았고, 늘어난 판매를 일본 내 생산이 맡은 몫도 커졌다.

| 지표 | 3월 기준 판정에 쓴 값 | 7~9월 실현값 |
|---|---:|---:|
| 판매 초과율 | 20.70% | 42.95% |
| 일본 내 생산 몫 | 17.70% | 25.74% |
| 7~9월 평균 생산지수 | 109.04 | 130.20 |

판매 초과율은 제조사 판매량이 평년 동월보다 얼마나 많았는지 월별로 구해 산술평균했다. 3월 판정은 1~3월 세 달을 사용했다. 생산 몫은 같은 기간의 생산 초과 대수 합계를 판매 초과 대수 합계로 나눈 값이다. 3월에 쓸 수 있었던 누적 구간은 2025년 9월부터 **7개월**이었다. **0.145**는 2026년 9월까지의 누적 몫, **0.328**은 그중 8~9월의 몫이다. [관측값 정의](../../src/sense27/signals.py)

**오차 21.16포인트 중 판매 초과율 상승의 기여는 13.98포인트, 일본 내 생산 몫 상승의 기여는 7.19포인트였다.** 월별 전망식에서는 두 비율을 곱한다. 각 목표월에서 판매율을 먼저 실현값으로 바꾼 경우와 생산 몫을 먼저 바꾼 경우의 기여를 평균해, 두 요인이 함께 변한 효과를 절반씩 배분했다. 이 값은 판정 지수의 **산술 분해**다. 규제나 선구매의 인과효과는 이 계산으로 추정할 수 없다. 두 기여의 합은 반올림 전에 전체 오차와 일치하며, 각각 소수 둘째 자리로 반올림해 더하면 0.01포인트 차이가 난다. [전망 계산식](../../src/sense27/forecast.py)

### 당시 관측으로 대안 규칙을 적용한 결과

2025년 9월~2026년 3월의 일곱 기준월에서 발주시차를 두 달로 고정했다. 기본 규칙은 최근 세 달의 판매 초과율과 선구매 시작 이후 누적 생산 몫을 쓴다. 아래에서 ‘판매율’은 판매 초과율이며, 각 행은 적힌 입력만 바꿨다. 최근 2·3개월 생산 몫은 해당 기준월에 끝나는 **연속 달력월**의 초과 대수로 구했다. 판정 입력은 각 기준월까지의 자료로 산출하고 허용 범위(판매 초과율 0~100%, 생산 몫 5~50%)로 잘랐다. 실제 생산은 사후 채점에만 썼다.

| 규칙 | 3월 예상 지수 | 10% 일치 | 10% 헛앞당김 | 10% 급증 포착 | 15% 일치 | 15% 헛앞당김 | 15% 급증 포착 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 기본 | 109.04 | 5/7 | 1 | 0 | 6/7 | 0 | 0 |
| 판매율 1개월 | 107.21 | 5/7 | 1 | 0 | 6/7 | 0 | 0 |
| 생산 몫 2개월 | 113.74 | 6/7 | 1 | 1 | 6/7 | 0 | 0 |
| 판매율 1개월 + 생산 몫 2개월 | 110.95 | 6/7 | 1 | 1 | 6/7 | 0 | 0 |
| 생산 몫 3개월 | 112.21 | 7/7 | 0 | 1 | 6/7 | 0 | 0 |
| 판매율 1개월 + 생산 몫 3개월 | 109.73 | 6/7 | 0 | 0 | 6/7 | 0 | 0 |
| 수입 보조 1개월 | 109.04 | 4/7 | 2 | 0 | 6/7 | 0 | 0 |
| 수입 보조 3개월 | 109.04 | 5/7 | 1 | 0 | 6/7 | 0 | 0 |

헛앞당김은 사전 판정만 앞당김이었던 횟수다. 급증 포착은 실제 앞당김이었던 유일한 구간(2026년 7~9월)을 3월 기준 판정에서 앞당겼는지 센 값이다. 최근 두 달의 생산 몫을 쓰면 10% 폭에서 **헛앞당김 한 번을 그대로 두고 급증 방향을 포착**했다. 15% 폭에서는 여덟 규칙 모두 유지였고 급증을 놓쳤다.

**최근 3개월 몫의 7/7은 관측 구간의 시작에 따라 6/7이 된다.** 기존 관측 도구처럼 2025년 9월을 시작으로 삼으면 10월 판정에는 9~10월만 들어간다. 달력상 직전 8월까지 포함했을 때는 맞았던 10월 판정이 헛앞당김으로 바뀐다. 두 정의 모두 2026년 3월 기준으로는 7~9월 급증을 포착했다.

**수입 보조 신호**는 기본 판매 초과율과 일본 완제품 수입 대수의 전년 동기 증가율 중 큰 값을 시장 초과율로 사용하는 탐색 규칙이다. 단월과 최근 석 달 합계를 각각 시험했으며 일곱 기준월 모두 전년 비교가 가능했다. 3월의 수입 증가율은 단월 **14.3%**, 석 달 합계 **15.2%**로 당시 기본 판매 초과율 **20.7%**보다 낮았다. 두 방식 모두 3월 판정은 그대로였고, 단월 신호는 폭 10%에서 2026년 2월 기준의 헛앞당김을 한 번 더 냈다.

**해석 한계와 D-02 결정.** 이 재생에서 급증은 한 번뿐이고 인접한 목표 구간은 두 달씩 겹친다. 당시 공표본의 개정 이력이 없어 현재 저장본을 귀속월로 잘라 사용했다. 대안 규칙은 급증을 본 뒤 골랐으므로 이 표의 일치 수로 다음 급증의 포착률을 추정할 수 없다. **D-02는 열어 두고 시점별 누적 생산 몫을 쓰는 현행 판정 규칙과 시나리오 기본값 0.145를 유지한다.** 누적 몫과 최근 2·3개월 몫을 적용한 판정을 함께 보여 주는 화면은 발표 뒤 과제로 남긴다. [결정 기록](../DECISIONS.md)

<details>
<summary>저장소 루트에서 오차 분해와 재생 표 재현</summary>

아래 명령은 두 관측 구간 정의의 표를 모두 출력한다.

```bash
PYTHONPATH=data/sense27/src .venv/bin/python -B - <<'PY'
from collections import defaultdict
from math import isclose
from statistics import mean
from sense27 import baseline, judge, scenarios, series, signals

bp, bs = baseline.monthly("production"), baseline.monthly("sales")
origins = series.month_range((2025, 9), (2026, 3))
target = series.month_range((2026, 7), (2026, 9))
p = series.meti("production", as_of=target[-1])
s = series.meti("sales", as_of=target[-1])

def share(months, production, sales):
    extra_sales = sum(sales[k] - bs[k[1]] for k in months)
    assert extra_sales > 0  # 이 재생에서 사용한 모든 관측 구간
    return sum(production[k] - bp[k[1]] for k in months) / extra_sales

march = judge.now(2, "2026-03")
ex = march["observed"]["excess"]
r0, h0 = ex["sales_excess_rate_last3"], ex["domestic_share"]
pred = march["scenarios"][0]["window_index"]
rates, actual_indices, sales_parts, share_parts = [], [], [], []
for k in target:
    m = k[1]
    r, h = s[k] / bs[m] - 1, share([k], p, s)
    scale = 100 * bs[m] / bp[m]
    rates.append(r)
    actual_indices.append(100 * p[k] / bp[m])
    sales_parts.append(scale * (r - r0) * (h0 + h) / 2)
    share_parts.append(scale * (h - h0) * (r0 + r) / 2)
actual = mean(actual_indices)
gap = actual - pred
assert isclose(mean(sales_parts) + mean(share_parts), gap)
print(f"| 판매 초과율 | {r0:.2%} | {mean(rates):.2%} |")
print(f"| 일본 내 생산 몫 | {h0:.2%} | {share(target, p, s):.2%} |")
print(f"| 7~9월 평균 생산지수 | {pred:.2f} | {actual:.2f} |")
print("오차 / 판매 기여 / 생산 몫 기여", *(f"{v:.2f}" for v in (gap, mean(sales_parts), mean(share_parts))))

params = scenarios.load()["parameters"]
print("3월 수입 전년비(단월, 3개월)", march["observed"]["imports"]["last_month_yoy_pct"],
      march["observed"]["imports"]["yoy_pct"])
sep = signals.observed("2026-09")["excess"]
print("생산 몫(기본, 9월까지 누적, 8~9월)",
      params["domestic_share_up"]["default"], sep["domestic_share"], sep["domestic_share_last2"])
def setting(name, value):
    low, high = params[name]["range"]
    return {"param": name, "value": max(low, min(high, value))}

def candidates(k, calendar):
    obs = signals.observed(series.ym(k))
    ex = obs["excess"]
    rate, part = ex["sales_excess_rate_last3"], ex["domestic_share"]
    latest_rate = ex["sales_excess_rate_by_month"][series.ym(k)]
    yield "기본", rate, part
    yield "판매율 1개월", latest_rate, part
    past_p, past_s = series.meti("production", as_of=k), series.meti("sales", as_of=k)
    for n in (2, 3):
        start = series.shift(k, 1 - n)
        if not calendar:
            start = max(start, signals.PREBUY_START)
        recent = round(share(series.month_range(start, k), past_p, past_s), 3)
        yield f"생산 몫 {n}개월", rate, recent
        yield f"판매율 1개월 + 생산 몫 {n}개월", latest_rate, recent
    for n, field in ((1, "last_month_yoy_pct"), (3, "yoy_pct")):
        yoy = obs["imports"].get(field)
        if yoy is not None:
            yield f"수입 보조 {n}개월", max(rate, yoy / 100), part

for calendar in (True, False):
    records = defaultdict(list)
    print("연속 달력월" if calendar else "선구매 시작월부터")
    for k in origins:
        for label, rate, part in candidates(k, calendar):
            changes = [setting("remaining_excess_rate", rate), setting("domestic_share_up", part)]
            for band in (10, 15):
                result = judge.now(2, series.ym(k), changes + [setting("band_pct", band)])
                order = series.parse_ym(result["order_month"])
                months = [series.shift(order, lag) for lag in (2, 3, 4)]
                realized = mean(100 * p[m] / bp[m[1]] for m in months)  # 사후 채점 전용
                row = result["scenarios"][0]
                truth = ("앞당김" if realized >= row["advance_threshold"] else
                         "축소" if realized <= row["reduce_threshold"] else "유지")
                records[label, band].append((result["decision"]["now"], truth, row["window_index"]))
                if band == 10 and label in ("생산 몫 3개월", "수입 보조 1개월") and result["decision"]["now"] == "앞당김":
                    print("앞당김 기준월", label, series.ym(k), "사후", truth)
    for label, band in records:
        if band != 10:
            continue
        cells = []
        for width in (10, 15):
            rows = records[label, width]
            hits = sum(a == b for a, b, _ in rows)
            false_advances = sum(a == "앞당김" and b != a for a, b, _ in rows)
            caught = sum(a == b == "앞당김" for a, b, _ in rows)
            cells.extend([f"{hits}/{len(rows)}", str(false_advances), str(caught)])
        print(f"| {label} | {rows[-1][2]:.2f} | " + " | ".join(cells) + " |")
PY
```

</details>

<details>
<summary>후속 질문의 축소월·조건 유지 동작을 다시 검사하는 명령</summary>

아래 명령은 현재 체크아웃의 런타임을 사용한다. 다른 버전을 대조하려면 `SENSE27_SRC`에 그 버전의 `data/sense27/src` 경로를 지정한다. 모의 함수 호출로 모델이 생략하거나 바꾼 인자를 시험하므로 API 키는 필요 없다.

11월 24일 17:05 사본에서는 판정 직후 축소를 물으면 시차 두 달을 유지했다. 기본 폭에서는 빠른 반동 경로만 2027-03, 폭 15%에서는 모두 계산 기간에 없음이었다. 다만 반대 근거를 사이에 끼우면 시차를 다시 물었다. 축소 시작 발주월은 해당 발주가 대응하는 세 달의 평균지수가 축소선 이하인 첫 달이다. 이 시차에서 2028-03까지의 생산으로 판단할 수 있는 마지막 발주월은 2027-11이다. 모의 호출은 대화와 다른 시차·폭 및 변경 폭을 받지 못하는 판정 재생 도구를 거부했으나, ‘지금’ 질문에 과거 기준월을, 선택한 B 경로에 A 경로를 추가하는 호출은 허용했다. 아래 결과를 이 기록과 비교하면 후속 버전에서 어떤 동작이 바뀌었는지 확인할 수 있다.

```bash
PYTHONPATH="${SENSE27_SRC:-data/sense27/src}" .venv/bin/python -B - <<'PY'
import json
from types import SimpleNamespace as Item
from sense27 import forecast, series
from sense27.agent_app import Conversation

first = "발주시차가 두 달이면 지금 일본향 ABS 공급 준비를 앞당겨야 하나요?"
wide = "판정 폭을 15%로 바꾸면 지금 발주는?"
cut = "그럼 언제부터 줄여야 하나요?"
counter = "반대 근거를 보여 주세요."
fit = "어느 시나리오에 가장 가까운가요?"
chat = Conversation()
for question in (first, cut, wide, cut, fit, counter, cut):
    reply = chat.ask(question)
    print(question, [t["args"] for t in reply["trace"] if t["tool"] == "judge_now"])
    print(reply.get("preview") or reply["answer"].splitlines()[0])

months = forecast.path("B_fast_from_april", as_of="2026-09")["months"]
print("생산 경로 끝 / 두 달 시차의 마지막 발주월", months[-1],
      series.ym(series.shift(series.parse_ym(months[-3]), -2)))

def model_probe(prior, question, name, args):
    chat = Conversation()
    for q in prior:
        chat.ask(q)
    call = Item(type="function_call", name=name, arguments=json.dumps(args), call_id="probe")
    responses = iter([Item(output=[call]), Item(output=[])])
    chat.provider, chat.model = "openai", "mock"
    chat.client = Item(responses=Item(create=lambda **kwargs: next(responses)))
    reply = chat.ask(question)
    for t in reply["trace"]:
        if t["tool"] == name:
            result = t["result"]
            print(name, t["args"], result.get("error") or result.get("decision", {}).get("now")
                  or result.get("scenario", {}).get("id"))

for name, args in (("judge_now", {}), ("judge_now", {"lead_months": 3}),
                   ("judge_now", {"changes": [{"param": "band_pct", "op": "set", "value": 10}]}),
                   ("compare_scenarios", {}), ("judge_replay", {"start": "2026-07", "end": "2026-09"})):
    model_probe([first, wide], cut, name, args)
model_probe([], first, "judge_now", {"as_of": "2026-07"})
model_probe(["4월부터 빠른 반동 시나리오의 생산 전망을 보여 주세요."],
            "그 시나리오의 전망을 다시 보여 주세요.", "run_forecast", {"scenario_id": "A_demand_holds"})
PY
```

</details>

## 판정 폭 결정 자료(D-01)

**10%와 15% 모두 실제 급증은 한 번뿐이라 최적 폭을 추정할 수 없다.** 판정 폭은 구매 담당자가 정하며 현재 기본값은 10%다. 표 A는 발주시차 2개월, 2025-09~2026-03의 7회 재생과 2026-09 실적 기준 2026-11 발주를 비교한다.<br>‘전체 판정 일치’는 사전 판정과 목표 3개월의 실제 평균 생산지수로 내린 사후 판정이 같은 횟수다. 표 A 상단은 각 열의 폭으로 실적을 판정한다(100+폭 이상 앞당김, 100−폭 이하 축소, 그 사이 유지). 하단은 사전 판정을 그대로 두고 모든 열의 실적에 기본 폭 10%의 기준선(110 이상 앞당김, 90 이하 축소)을 적용한다.

| 표 A · 판정 폭 | 5% | 8% | **10%** | 12% | 13% | **15%** | 20% | 25% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 지금 발주 | 앞당김 | 앞당김 | 앞당김 | 앞당김 | 유지 | 유지 | 유지 | 유지 |
| 과거 앞당김(회) | 7 | 3 | 1 | 0 | 0 | 0 | 0 | 0 |
| 그중 맞은 앞당김(회) | 5 | 3 | 0 | 0 | 0 | 0 | 0 | 0 |
| 그중 헛앞당김(회) | 2 | 0 | 1 | 0 | 0 | 0 | 0 | 0 |
| 놓친 급증(회) | 0 | 0 | 1 | 1 | 1 | 1 | 1 | 1 |
| 전체 판정 일치 | 5/7 | 7/7 | 5/7 | 6/7 | 6/7 | 6/7 | 6/7 | 6/7 |
| **사후 110 고정** · 맞은 앞당김(회) | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| 사후 110 고정 · 헛앞당김(회) | 6 | 2 | 1 | 0 | 0 | 0 | 0 | 0 |
| 사후 110 고정 · 놓친 급증(회) | 0 | 0 | 1 | 1 | 1 | 1 | 1 | 1 |
| 사후 110 고정 · 전체 판정 일치 | 1/7 | 5/7 | 5/7 | 6/7 | 6/7 | 6/7 | 6/7 | 6/7 |

| 표 B · 11월 발주 | 1개월 · 모든 경로 | 2개월 · 모든 경로 | 3개월 · 수요 유지 / 여름 뒤 긴 반동 | 3개월 · 4월부터 빠른 반동 | 3개월 · 작은 선구매·빠른 반동 |
|---|---:|---:|---:|---:|---:|
| 목표 3개월 평균지수 | 111.87 | 112.71 | 108.89 | 106.86 | 108.02 |
| 앞당김 → 유지 경계 폭(약) | 11.870% | 12.705% | 8.888% | 6.861% | 8.019% |

**롯데 입력** · 실제 소재 발주시차 `____`개월 · 헛앞당김 1회당 한 달 일찍 쌓는 재고의 보유비 `____`원 · 급증을 놓친 1회당 결품·긴급 조달 비용 `____`원. 표 B에서 실제 시차를 고르면 반올림 전 경계 폭까지는 앞당김, 그보다 넓으면 유지다. 서로 다른 폭의 비용을 비교할 때는 사후 급증 기준을 하나로 고정해 다시 센다. 표 A 하단은 110으로 고정한 예다. 헛앞당김과 놓친 급증 횟수에 각각 입력한 비용을 곱해 더하면 폭별 부담을 비교할 수 있다. 실제 시차가 2개월과 다르면 그 시차로 횟수부터 다시 센다.<br>기준선을 바꾸면 두 달 시차에서 10%는 다섯 기준선 모두 앞당김이고, 15%는 유지 2개·앞당김 3개다. [S1 기준선 민감도 표 1과 재현 명령](digest_r1_eng.md#기준선과-가정의-민감도2026-11-24) · `git show 6764e5a:data/sense27/docs/digest_r1_eng.md`
<details><summary>표 A·B 재현 명령(저장소 루트)</summary>

```bash
PYTHONPATH=data/sense27/src .venv/bin/python -B -c 'from sense27 import baseline, judge, series
production, normal = series.meti("production", as_of=(2026, 9)), baseline.monthly("production")
for width in (5, 8, 10, 12, 13, 15, 20, 25):
    changes = [{"param": "band_pct", "op": "set", "value": width}]
    by_width, fixed = [], []
    for origin in series.month_range((2025, 9), (2026, 3)):
        result = judge.now(2, series.ym(origin), changes)
        months = [series.shift(series.parse_ym(result["order_month"]), lag) for lag in (2, 3, 4)]
        actual = sum(100 * production[m] / normal[m[1]] for m in months) / len(months)
        for scores, band in ((by_width, width), (fixed, 10)):
            predicted, observed = result["decision"]["now"], judge._action(actual, 100 + band, 100 - band)
            advance, surge = predicted == "앞당김", observed == "앞당김"
            scores.append((advance, advance and surge, advance and not surge, surge and not advance, predicted == observed))
    print(width, judge.now(2, "2026-09", changes)["decision"]["now"], "폭별", *map(sum, zip(*by_width)), "사후 110 고정", *map(sum, zip(*fixed)))
for lead in (1, 2, 3):
    for row in judge.now(lead, "2026-09")["scenarios"]:
        print(lead, row["label"], "{0:.2f} {1:.3f}%".format(row["window_index"], row["window_index"] - 100))'
```
</details>

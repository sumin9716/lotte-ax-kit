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

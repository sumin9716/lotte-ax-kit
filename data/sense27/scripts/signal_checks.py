"""docs/06_데이터_노트.md '추가 확인' 6~11번의 숫자를 다시 계산한다(모델 아님, 집계만).
사용: python scripts/signal_checks.py data/series
기준 품목: METI 품목 0113(세퍼레이트 실내기 4.0kW 이하) = 가정용 에어컨의 근사.
"""
import collections
import csv
import pathlib
import statistics as st
import sys

ITEM = "0113"
BASE_YEARS = range(2021, 2026)          # 평년 = 2021~2025


def load_meti(fp):
    d = collections.defaultdict(dict)
    for r in csv.DictReader(open(fp, encoding="utf-8-sig")):
        if r["item_code"] == ITEM:
            y, m = map(int, r["period"].split("-"))
            d[r["measure"]][(y, m)] = float(r["value"])
    return d["生産数量"], d["販売数量"], d["月末在庫数量"], d["受入数量"]


def tot(s, keys):
    return sum(s[k] for k in keys)


def pct(new, old):
    return f"{new / old * 100 - 100:+.1f}%"


def k(x):
    return f"{x / 1000:,.0f}"


def section(title):
    print(f"\n== {title}")


def main():
    folder = pathlib.Path(sys.argv[1])
    P, S, I, R = load_meti(folder / "japan_ac_production_monthly_meti.csv")
    last = max(P)

    section("6. 기간을 1~9월로 맞춘 비교 (천 대)")
    ms25 = [(2025, m) for m in range(1, 10)]
    ms26 = [(2026, m) for m in range(1, 10)]
    for name, s in (("국내 생산", P), ("受入(수입·타사 구매·사내 이동)", R), ("제조사 판매", S)):
        print(f"{name}: {k(tot(s, ms25))} → {k(tot(s, ms26))} {pct(tot(s, ms26), tot(s, ms25))}")
    # 공업회 출하: 1~10월 누계와 10월 값, 각각의 전년비로 1~9월을 역산
    cum, cum_ratio, octv, oct_ratio = 10621, 1.245, 751, 1.587
    j26, j25 = cum - octv, cum / cum_ratio - octv / oct_ratio
    print(f"공업회 출하(역산): {j25:,.0f} → {j26:,.0f} {pct(j26, j25)}")

    section("7. 급증분은 언제, 어디서 채워졌나 (전년 동기 대비)")
    spans = {
        "급증 첫 11개월(2025-09~2026-07)": [(2025, m) for m in range(9, 13)] + [(2026, m) for m in range(1, 8)],
        "2026-08~09": [(2026, 8), (2026, 9)],
    }
    for label, keys in spans.items():
        prev = [(y - 1, m) for y, m in keys]
        print(label, "| 생산", pct(tot(P, keys), tot(P, prev)), "| 受入", pct(tot(R, keys), tot(R, prev)),
              "| 판매", pct(tot(S, keys), tot(S, prev)))

    section("8. 제조사 재고: 수준이 아니라 판매 대비(월말 재고 ÷ 당월 판매)")
    print("월   " + " ".join(f"{y:>6}" for y in range(2021, last[0] + 1)))
    for m in range(1, 13):
        cells = [f"{I[(y, m)] / S[(y, m)]:6.2f}" if (y, m) in I else "     -" for y in range(2021, last[0] + 1)]
        print(f"{m:02d}   " + " ".join(cells))

    section("9. 평년의 잡음: 한 달 값이 나머지 4개 연도 동월 평균에서 벗어난 폭 (60개월)")
    def noise(name, f):
        dev = []
        for y in BASE_YEARS:
            for m in range(1, 13):
                others = st.mean(f(yy, m) for yy in BASE_YEARS if yy != y)
                dev.append(abs(f(y, m) / others * 100 - 100))
        dev.sort()
        print(f"{name}: 중앙값 {dev[30]:.1f}%, 90% 지점 {dev[53]:.1f}%, 최대 {dev[-1]:.1f}%, 10% 넘은 달 {sum(x > 10 for x in dev)}개")
    noise("생산", lambda y, m: P[(y, m)])
    noise("판매", lambda y, m: S[(y, m)])
    noise("재고÷판매", lambda y, m: I[(y, m)] / S[(y, m)])
    print("최근 3개월 생산, 평년 동월 대비:",
          ", ".join(f"{y}-{m:02d} {P[(y, m)] / st.mean(P[(yy, m)] for yy in BASE_YEARS) * 100 - 100:+.0f}%"
                    for y, m in sorted(P)[-3:]))

    fp = folder / "jp_ac_imports_monthly_by_origin_comtrade.csv"
    if fp.exists():
        section("10. 일본의 에어컨 수입(HS 841510), 원산지별 (천 대)")
        q = collections.defaultdict(dict)
        for r in csv.DictReader(open(fp, encoding="utf-8-sig")):
            q[r["partner"]][r["month"]] = float(r["qty"] or 0)
        def s(name, year, a, b):
            return sum(q[name].get(f"{year}-{m:02d}", 0) for m in range(a, b + 1))
        for a, b, label in ((1, 9, "1~9월"), (1, 7, "1~7월"), (8, 9, "8~9월")):
            for name in ("World", "China", "Thailand"):
                new, old = s(name, 2026, a, b), s(name, 2025, a, b)
                print(f"{label} {name}: {k(old)} → {k(new)} {pct(new, old)} (증가 {k(new - old)})")

    fp = folder / "kr_abs_exports_monthly_by_partner_comtrade.csv"
    if fp.exists():
        section("11. 한국의 대일 ABS 수출이 일본 내 생산을 앞서는가 (전년 동월 대비 증감률의 상관, 2023~2025)")
        ex = collections.defaultdict(float)
        for r in csv.DictReader(open(fp, encoding="utf-8-sig")):
            if r["partner"] == "Japan":
                y, m = map(int, r["month"].split("-"))
                ex[(y, m)] += float(r["net_weight_kg"] or 0)

        def back(key, n):
            t = key[0] * 12 + key[1] - 1 - n
            return t // 12, t % 12 + 1

        growth = lambda data, key: data[key] / data[back(key, 12)] - 1
        months = [(y, m) for y in (2023, 2024, 2025) for m in range(1, 13)]
        for lag in range(4):
            ks = [key for key in months if back(key, lag + 12) in ex]
            a, b = [growth(ex, back(key, lag)) for key in ks], [growth(P, key) for key in ks]
            ma, mb = st.mean(a), st.mean(b)
            r = sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b)) ** 0.5
            print(f"수출이 {lag}개월 앞설 때: {r:+.2f} (표본 {len(ks)}개월)")


if __name__ == "__main__":
    main()

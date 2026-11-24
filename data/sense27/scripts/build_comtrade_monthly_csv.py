"""collect_comtrade_monthly.py가 받아 둔 월별 JSON을 CSV 한 장으로 합친다.
사용: python build_comtrade_monthly_csv.py <JSON 폴더> <출력 CSV>
열: month,partner_code,partner,qty,qty_unit,net_weight_kg,value_usd
"""
import csv, json, pathlib, sys

def main():
    src, out = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
    rows = []
    for fp in sorted(src.glob("*.json")):
        try:
            data = json.load(open(fp, encoding="utf-8")).get("data") or []
        except Exception as e:          # 깨진 파일은 건너뛰고 알린다
            print("skip", fp.name, e, file=sys.stderr); continue
        for r in data:
            p = str(r.get("period", ""))
            if len(p) != 6:
                continue
            rows.append([f"{p[:4]}-{p[4:]}", r.get("partnerCode"), r.get("partnerDesc"),
                         r.get("qty"), r.get("qtyUnitAbbr"), r.get("netWgt"), r.get("primaryValue")])
    rows.sort(key=lambda x: (x[0], x[1] if x[1] is not None else -1))
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["month", "partner_code", "partner", "qty", "qty_unit", "net_weight_kg", "value_usd"])
        w.writerows(rows)
    print(len(rows), "rows,", len({r[0] for r in rows}), "months ->", out)

if __name__ == "__main__":
    main()

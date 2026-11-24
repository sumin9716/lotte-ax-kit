"""METI 생산동태통계(生産動態統計) 워크북에서 에어컨 품목의 월별 생산·판매·재고를 뽑아 CSV로 만든다.

입력: 연보(nenpo/YYYY/h2daaYYYYk.xlsx), 연간보정 시계열(kakuho/YYYY/h2daaYYYY_hosei_jikei.xlsx),
      최신 확보 시계열(kakuho/YYYY/h2daaYYYYMM_jikei.xlsx) — 통계표 일람 페이지에서 내려받는다.
      https://www.meti.go.jp/statistics/tyo/seidou/result/ichiran/08_seidou.html
사용: python build_meti_ac_series.py <워크북 폴더> <출력 csv>
같은 달이 여러 파일에 있으면 파일명이 뒤인(더 최근에 공표된) 값을 쓴다.
"""
import csv, re, sys, zipfile, pathlib
from openpyxl import load_workbook

MONTH_CODE = re.compile(r"^(\d{4})00(\d{2})(\d{2})$")   # 시간축 코드: YYYY00MMMM (앞뒤 MM이 같으면 월)

def month_columns(code_row, label_row):
    cols = {}
    for j, c in enumerate(code_row):
        m = MONTH_CODE.match(str(c)) if c is not None else None
        if m and m.group(2) == m.group(3) and 1 <= int(m.group(2)) <= 12:
            cols[j] = f"{m.group(1)}-{m.group(2)}"
    if not cols:  # 코드 행이 없으면 YYYYMM 라벨로 판단
        for j, c in enumerate(label_row):
            s = str(c) if c is not None else ""
            if re.fullmatch(r"\d{6}", s):
                cols[j] = f"{s[:4]}-{s[4:]}"
    return cols

def num(v):
    if v is None: return None
    if isinstance(v, (int, float)): return float(v)
    s = str(v).replace(",", "").strip()
    try: return float(s)
    except ValueError: return None    # 'X'(비공개), '-' 등

def main():
    folder, out = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
    data, names = {}, {}
    for fp in sorted(folder.glob("h2daa*.xlsx"), key=lambda p: (re.sub(r"\D", "", p.stem)[:6].ljust(6, "9"), p.name)):
        if not zipfile.is_zipfile(fp):
            print("건너뜀(엑셀 아님):", fp.name); continue
        wb = load_workbook(fp, read_only=True, data_only=True)
        if "実数表" not in wb.sheetnames:
            print("건너뜀(実数表 없음):", fp.name); continue
        it = wb["実数表"].iter_rows(values_only=True)
        code_row, label_row = next(it), next(it)
        cols = month_columns(code_row, label_row)
        n = 0
        for r in it:
            name = str(r[5]) if len(r) > 5 and r[5] is not None else ""
            if "エアコン" not in name or "乗用車" in name or "輸送機械" in name:
                continue
            item, measure, unit = str(r[1]), str(r[6]), str(r[7])
            names[item] = name
            for j, per in cols.items():
                v = num(r[j]) if j < len(r) else None
                if v is not None:
                    data[(per, item, measure, unit)] = (v, fp.name); n += 1
        print(f"{fp.name}: 월 {min(cols.values(), default='-')}~{max(cols.values(), default='-')}, 값 {n}개")
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f); w.writerow(["period", "item_code", "item_name", "measure", "unit", "value", "source_file"])
        for (per, item, measure, unit), (v, src) in sorted(data.items()):
            w.writerow([per, item, names[item], measure, unit, v, src])
    print("행", len(data), "→", out)
    for item, name in sorted(names.items()): print("  ", item, name)

if __name__ == "__main__":
    main()

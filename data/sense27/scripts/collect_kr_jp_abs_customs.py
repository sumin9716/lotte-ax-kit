"""관세청 한국→일본 ABS 월별 수출과 전년도 UN Comtrade 자료를 대조한다."""

import csv
from datetime import date
from decimal import Decimal
from getpass import getpass
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen
from xml.etree import ElementTree as ET


SERIES = Path(__file__).resolve().parents[1] / "data" / "series"
ENDPOINT = "https://apis.data.go.kr/1220000/nitemtrade/getNitemtradeList"
OUTPUT = SERIES / "kr_abs_exports_to_japan_monthly_customs_2026.csv"


def read_month(xml, month):
    root = ET.fromstring(xml)
    if root.findtext(".//resultCode") not in {"00", "0000"}:
        code = root.findtext(".//resultCode") or root.findtext(".//returnReasonCode")
        raise ValueError(f"{month} 관세청 응답 오류 (코드 {code or '확인 불가'})")
    expected = {"390330", "3903300000"}
    products = {}
    for row in root.findall(".//item"):
        period = row.findtext("year", "").strip().replace(".", "").replace("-", "")
        if period != month or row.findtext("statCd", "").strip() != "JP":
            continue
        code = row.findtext("hsCd", "").strip()
        if code not in expected and not (len(code) == 10 and code.startswith("390330") and code.isdigit()):
            continue
        if code in products:
            raise ValueError(f"{month} 같은 품목 행이 두 번 나와 합산을 중지했습니다.")
        values = [row.findtext(k, "").strip().replace(",", "") for k in ("expWgt", "expDlr")]
        if not all(v.isdecimal() for v in values):
            raise ValueError(f"{month} 수출중량 또는 금액을 확인할 수 없습니다.")
        products[code] = tuple(map(int, values))
    if not products:
        raise ValueError(f"{month} 일본·HS 390330 자료가 없습니다.")
    if "390330" in products:
        return products["390330"]
    return tuple(map(sum, zip(*products.values())))


def previous_year():
    path = SERIES / "kr_abs_exports_monthly_by_partner_comtrade.csv"
    baseline = {}
    with path.open(encoding="utf-8-sig", newline="") as source:
        for row in csv.DictReader(source):
            if row["partner_code"] == "392" and "2025-01" <= row["month"] <= "2025-10":
                month = row["month"][-2:]
                if month in baseline:
                    raise ValueError(f"2025-{month} 비교 자료가 중복됩니다.")
                baseline[month] = Decimal(row["net_weight_kg"])
    if set(baseline) != {f"{month:02d}" for month in range(1, 11)}:
        raise ValueError("2025년 1~10월 비교 자료가 불완전합니다.")
    return baseline


def main():
    baseline = previous_year()
    key = os.environ.get("DATA_GO_KR_SERVICE_KEY") or getpass("공공데이터포털 인증키 (화면에 표시되지 않음): ")
    key = key.strip()
    if not key:
        raise ValueError("공공데이터포털 인증키가 필요합니다.")
    rows = []
    for month, prior in sorted(baseline.items()):
        period = "2026" + month
        params = dict(serviceKey=key, strtYymm=period, endYymm=period, hsSgn="390330",
                      cntyCd="JP", numOfRows=100, pageNo=1)
        with urlopen(ENDPOINT + "?" + urlencode(params), timeout=25) as response:
            kg, usd = read_month(response.read(), period)
        change = f"{100 * (kg - prior) / prior:.2f}" if prior else ""
        rows.append((f"2026-{month}", kg, usd, prior, change, date.today().isoformat()))
    with NamedTemporaryFile(mode="w", encoding="utf-8-sig", newline="", dir=SERIES, delete=False) as tmp:
        temp_path = Path(tmp.name)
        try:
            writer = csv.writer(tmp)
            writer.writerow(("month", "customs_net_weight_kg", "customs_value_usd",
                             "comtrade_prior_year_net_weight_kg", "yoy_pct", "retrieved_on"))
            writer.writerows(rows)
            tmp.flush()
            os.replace(temp_path, OUTPUT)
        finally:
            temp_path.unlink(missing_ok=True)
    current, prior = sum(r[1] for r in rows), sum(baseline.values())
    print(f"{OUTPUT}\n2026년 1~10월 {current:,} kg, 2025년 동기 {prior:,} kg, 증감률 {(current / prior - 1) * 100:+.2f}%")


if __name__ == "__main__":
    try:
        main()
    except HTTPError as exc:
        sys.exit(f"관세청 HTTP {exc.code}. 서비스 활용 승인과 인증 상태를 확인하세요.")
    except (URLError, TimeoutError):
        sys.exit("관세청 서버에 연결할 수 없습니다. 네트워크 연결을 확인하세요.")
    except (ValueError, ET.ParseError) as exc:
        sys.exit(str(exc))

"""UN Comtrade 공개(preview) API로 HS6 품목의 월별 무역을 상대국별로 모은다(키 불필요).
제한: 호출당 1개 기간, 호출 간격을 두지 않으면 429. 이미 받은 달은 건너뛴다(이어받기 가능).
사용: python collect_comtrade_monthly.py <저장폴더> <hs6> <시작YYYYMM> <끝YYYYMM> [간격초=9.5] [신고국=410] [흐름=X]
  한국 ABS 수출:       ... raw/kr_abs 390330 202201 202512
  일본 에어컨 수입:    ... raw/jp_ac 841510 202101 202609 9.5 392 M
신고국 코드: 한국 410, 일본 392. 흐름: X 수출, M 수입. 한국 신고분은 2025-12까지만 올라와 있었다(2026-11-24 확인).
"""
import json, sys, time, urllib.request, urllib.parse, urllib.error, pathlib

def months(a, b):
    y, m = divmod(a, 100)
    while y * 100 + m <= b:
        yield y * 100 + m
        m += 1
        if m > 12: y, m = y + 1, 1

def main():
    out = pathlib.Path(sys.argv[1]); hs = sys.argv[2]; a, b = int(sys.argv[3]), int(sys.argv[4])
    gap = float(sys.argv[5]) if len(sys.argv) > 5 else 9.5
    reporter = int(sys.argv[6]) if len(sys.argv) > 6 else 410
    flow = sys.argv[7] if len(sys.argv) > 7 else "X"
    out.mkdir(parents=True, exist_ok=True)
    for per in months(a, b):
        fp = out / f"{reporter}_{flow}_{hs}_{per}.json"
        if fp.exists() and fp.stat().st_size > 50:
            continue
        q = dict(reporterCode=reporter, flowCode=flow, partner2Code=0, customsCode="C00", motCode=0, includeDesc="true", period=per, cmdCode=hs)
        url = "https://comtradeapi.un.org/public/v1/preview/C/M/HS?" + urllib.parse.urlencode(q)
        for attempt in range(4):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=45) as r:
                    body = r.read()
                n = len(json.loads(body).get("data") or [])
                fp.write_bytes(body); print(per, "rows", n, flush=True); break
            except urllib.error.HTTPError as e:
                print(per, "HTTP", e.code, "재시도", attempt, flush=True); time.sleep(35 if e.code == 429 else 10)
            except Exception as e:
                print(per, type(e).__name__, e, flush=True); time.sleep(10)
        time.sleep(gap)
    print("DONE", flush=True)

if __name__ == "__main__":
    main()

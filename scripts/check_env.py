#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""환경 점검: 파이썬·패키지·API 키(값은 출력하지 않음)·네트워크·포트. 본선 전날과 당일 아침에 한 번씩."""
import importlib
import os
import socket
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    pass

ok = True


def line(flag, text):
    global ok
    ok &= flag
    print(("  [OK] " if flag else "  [!!] ") + text)


print("파이썬")
line(sys.version_info >= (3, 11), f"{sys.version.split()[0]} (3.11 이상 권장)")
print("패키지")
for mod in ("numpy", "pandas", "openpyxl", "streamlit", "altair", "openai", "anthropic", "dotenv", "pytest"):
    try:
        m = importlib.import_module(mod)
        line(True, f"{mod} {getattr(m, '__version__', '')}")
    except ImportError:
        line(False, f"{mod} 없음 → pip install -r requirements.txt")
print("API 키(값은 표시하지 않음)")
for k in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
    v = os.getenv(k, "")
    print(f"  [{'OK' if v else '--'}] {k}: {'설정됨(' + str(len(v)) + '자)' if v else '없음(오프라인 답변으로 시연 가능)'}")
print(f"  모델: OPENAI_MODEL={os.getenv('OPENAI_MODEL', '(기본 gpt-6.1-sol)')}, ANTHROPIC_MODEL={os.getenv('ANTHROPIC_MODEL', '(기본 claude-sonnet-5-5)')}")
print("네트워크(응답 코드만 확인)")
for url in ("https://api.openai.com/v1/models", "https://api.anthropic.com/v1/models", "https://fred.stlouisfed.org", "https://pypi.org/simple/"):
    try:
        urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=5)
        print(f"  [OK] {url}")
    except urllib.error.HTTPError as e:  # 401/403/405도 '닿았다'는 뜻
        print(f"  [OK] {url} (HTTP {e.code}, 연결됨)")
    except Exception as e:
        print(f"  [--] {url} 연결 안 됨: {type(e).__name__} → 핫스팟·오프라인 시연 준비")
print("포트")
s = socket.socket()
free = s.connect_ex(("127.0.0.1", 8501)) != 0
s.close()
print(f"  [{'OK' if free else '--'}] 8501 {'비어 있음' if free else '사용 중(streamlit run app.py --server.port 8502)'}")
print("자료")
line((ROOT / "data" / "sample" / "mock_pack").exists(), "모의 과제팩 data/sample/mock_pack")
print("\n결과:", "필수 항목 통과" if ok else "빠진 항목이 있어요(위 [!!] 확인)")
sys.exit(0 if ok else 1)

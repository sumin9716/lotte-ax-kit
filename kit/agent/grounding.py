# -*- coding: utf-8 -*-
"""답변 속 숫자가 도구 결과에서 나왔는지 확인한다(숫자 지어내기 방지).

도구 결과(JSON)의 모든 숫자를 모아, 답변의 숫자가 그중 하나와 표시 자릿수 안에서 맞는지 본다.
퍼센트는 0.04와 4%를 같은 값으로 본다. 연·월·차수 같은 작은 정수와 날짜는 검사하지 않는다.
"""
from __future__ import annotations

import json
import re

NUM = re.compile(r"(?<![\w.])([+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?|[+-]?\d+(?:\.\d+)?)\s*(%|퍼센트|톤|t\b)?")
DATE = re.compile(r"\b(19|20)\d{2}[-./년]\s?\d{1,2}(?:[-./월]\s?\d{1,2})?일?|\b(19|20)\d{2}(?:년)?")
MONTH_DAY = re.compile(r"(?:\d{1,2}월\s?)?\d{1,2}일|\d{1,2}월(?=\s|$|[^\d])|(?<![\d./])(?:0?[1-9]|1[0-2])/(?:0?[1-9]|[12]\d|3[01])(?![\d./])")  # 연도 없는 날짜(10월 28일, 28일, 12월, 10/28)


def _collect(obj, out: list):
    if isinstance(obj, bool):
        return
    if isinstance(obj, (int, float)):
        out.append(float(obj))
    elif isinstance(obj, str):
        for m in NUM.finditer(DATE.sub(" ", obj)):
            try:
                out.append(float(m.group(1).replace(",", "")))
            except ValueError:
                pass
    elif isinstance(obj, dict):
        for v in obj.values():
            _collect(v, out)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _collect(v, out)


def numbers_in_text(text: str) -> list[tuple[str, float, int, bool]]:
    """(원문, 값, 소수 자릿수, 퍼센트 여부)."""
    clean = MONTH_DAY.sub(" ", DATE.sub(" ", text))
    clean = re.sub(r"M\+\d", " ", clean)  # 차수 표기
    out = []
    for m in NUM.finditer(clean):
        raw = m.group(1)
        v = float(raw.replace(",", ""))
        dec = len(raw.split(".")[1]) if "." in raw else 0
        out.append((m.group(0).strip(), v, dec, (m.group(2) or "") in ("%", "퍼센트")))
    return out


def _match(v: float, dec: int, pct: bool, pool: list[float]) -> bool:
    tol = 0.5 * 10 ** (-dec) + 1e-9
    av = abs(v)
    for p in pool:
        ap = abs(p)
        if abs(av - ap) <= max(tol, 0.0005 * ap):  # 같은 값(반올림 표시 포함)
            return True
        if pct and abs(av - ap * 100) <= tol:  # 0.04 ↔ 4%
            return True
    return False


def check(answer: str, tool_results: list, question: str = "", small_int: int = 12) -> dict:
    """{'grounded': bool, 'unverified': [원문...], 'checked': n}. 부호는 보지 않는다('8% 감소' = -8%)."""
    pool: list[float] = []
    for r in tool_results:
        if isinstance(r, str) and r.strip().startswith(("{", "[")):
            try:
                r = json.loads(r)
            except ValueError:
                pass
        _collect(r, pool)
    _collect(question, pool)
    unverified, checked = [], 0
    for raw, v, dec, pct in numbers_in_text(answer):
        if dec == 0 and abs(v) <= small_int:
            continue  # 월, 차수, 개수 같은 작은 정수
        checked += 1
        if not _match(v, dec, pct, pool):
            unverified.append(raw)
    return {"grounded": not unverified, "unverified": unverified, "checked": checked}

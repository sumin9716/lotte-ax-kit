"""기간을 지정한 공개 실적 질문을 월별 원자료 조회로 연결한다."""
from __future__ import annotations

import re

from . import series
from .agent_views import num, render


METRICS = {"생산": "jp_production", "판매": "jp_sales", "재고": "jp_inventory",
           "수입": "jp_imports", "수출": "kr_abs_exports", "출하": "jema_shipments"}
YEAR = r"(?<!\d)((?:19|20)\d{2})(?!\d)"
MONTH = re.compile(r"(\d{1,2})\s*월")
COUNTRIES = {r"세계|전체\s*(?:ABS\s*)?수출|한국\s*전체|모든\s*국가": ("World", "전 세계"),
             "일본|대일": ("Japan", "일본"), "중국|대중": ("China", "중국"),
             "태국": ("Thailand", "태국"), "베트남": ("Viet Nam", "베트남"),
             "말레이시아": ("Malaysia", "말레이시아"), "독일": ("Germany", "독일"),
             "인도네시아": ("Indonesia", "인도네시아"), "프랑스": ("France", "프랑스"),
             "영국": ("United Kingdom", "영국"), "필리핀": ("Philippines", "필리핀"),
             "싱가포르": ("Singapore", "싱가포르"), "호주": ("Australia", "호주")}
YOY = re.compile(r"전년\s*(?:비|동기|동월|대비|보다)|작년\s*(?:동월|보다)|지난해보다|증감률")
DESTINATION = re.compile(r"(?<![가-힣])([가-힣A-Za-z]{2,}?)(?:행|향|산|으로의|으로|로)\s*(?=ABS|에어컨|수출|수입|물량|은|\s|$)", re.I)


def _periods(q, year):
    # ISO 표기를 한글 표기로 통일하면 뒤따르는 월에도 명시한 연도를 그대로 적용한다.
    q = re.sub(YEAR + r"\s*[-./]\s*(\d{1,2})(?!\d)", r"\1년 \2월", q)
    q = re.sub(r"(\d{1,2})(?=\s*[~～–]\s*\d{1,2}\s*월)", r"\1월", q)
    months = [int(value) for value in MONTH.findall(q)]
    if any(m < 1 or m > 12 for m in months):
        raise ValueError("실적을 조회할 월을 1월에서 12월 사이로 지정해 주세요.")
    if months:
        dates = [f"{year}-{month:02}" for month in months]
        if len(dates) == 1 and re.search(r"월\s*까지", q):
            return [(f"{year}-01", dates[0])]
        if len(dates) == 1 and re.search(r"월\s*부터\s*(?:연말|그해\s*말)", q):
            return [(dates[0], f"{year}-12")]
        if len(dates) > 1 and re.search(r"[~～–]|부터|에서|사이", q):
            if dates[0] > dates[-1]:
                raise ValueError("요청한 시작월과 종료월의 순서를 확인해 주세요.")
            return [(dates[0], dates[-1])]
        return [(date, date) for date in dict.fromkeys(dates)]
    quarter = re.search(r"([1-4])\s*분기", q)
    if quarter:
        last = int(quarter[1]) * 3
        return [(f"{year}-{last - 2:02}", f"{year}-{last:02}")]
    if "상반기" in q:
        return [(f"{year}-01", f"{year}-06")]
    if "하반기" in q:
        return [(f"{year}-07", f"{year}-12")]
    if re.search(r"회계\s*연도|회계\s*년도|FY", q, re.I):
        return [(f"{year}-04", f"{int(year) + 1}-03")]
    return [(f"{year}-01", f"{year}-12")]


def _partners(name, question):
    if name == "kr_abs_exports":
        specified = [country for pattern, country in COUNTRIES.items() if re.search(pattern, question, re.I)]
        return specified or [("World", "전 세계"), ("Japan", "일본")]
    if name == "jp_imports":
        origins = [country for pattern, country in COUNTRIES.items()
                   if country[0] != "Japan" and re.search(pattern, question)]
        if re.search(r"한국산|한국에서|한국으로부터", question):
            origins.append(("Rep. of Korea", "한국"))
        return origins or [("World", "전 세계")]
    return [(None, "")]


def _quantity(value, unit, tonnes=None):
    text = f"{num(value, 2)}{unit}"
    if tonnes is not None:
        text += f" ({num(tonnes, 5)}톤)"
    return text


def _describe(result, partner_label, monthly, yoy):
    if "error" in result:
        return render("lookup_series", result)
    info, rows = result["period_summary"], result["rows"]
    start, end = info["start"], info["end"]
    period = start if start == end else f"{start}~{end}"
    name = result["series"]
    if name == "kr_abs_exports":
        label = f"한국의 {partner_label} 대상 ABS 수출(HS 390330)"
    elif name == "jp_imports":
        label = f"일본의 {partner_label}산 에어컨 수입(HS 841510)" if partner_label != "전 세계" else "일본의 전체 에어컨 수입(HS 841510)"
    else:
        label = result["label"]
    lines = [f"{period} · {label}"]
    if start != end and (not monthly or not info["complete"]):
        if "annual_value" in info:
            lines.append("공식 연간 집계는 " + _quantity(info["annual_value"], result["unit"], info.get("annual_tonnes")) + "입니다.")
            if not info["complete"]:
                lines.append(f"월별로 저장된 실적은 {info['expected_months']}개월 중 {info['reported_months']}개월입니다.")
            elif info.get("annual_matches_months") is False:
                lines.append("저장된 월별 실적의 합계는 " + _quantity(info["total"], result["unit"], info.get("total_tonnes")) + "입니다.")
        elif name == "jp_inventory" and rows and rows[-1]["month"] == end:
            lines.append(f"기말인 {end} 월말 재고는 {_quantity(rows[-1]['value'], result['unit'])}입니다.")
        elif info["total"] is not None:
            lines.append("기간 합계는 " + _quantity(info["total"], result["unit"], info.get("total_tonnes")) + "입니다.")
        elif not info["complete"]:
            available = f" ({rows[0]['month']}~{rows[-1]['month']})" if rows else ""
            lines.append(f"요청한 {info['expected_months']}개월 중 {info['reported_months']}개월{available}의 실적이 있습니다. "
                         "요청 기간 전체의 실적을 확인할 수 없습니다.")
    if monthly or start == end:
        for row in rows:
            line = f"- {row['month']} · {_quantity(row['value'], result['unit'], row.get('tonnes'))}"
            if yoy and row["yoy_pct"] is not None:
                line += f" · 전년 동월 대비 {row['yoy_pct']:+.1f}%"
            elif yoy:
                line += " · 비교할 전년 동월 실적이 없습니다."
            lines.append(line)
        if not rows and start == end:
            lines.append("이 달의 저장된 실적이 없습니다.")
    elif yoy and info["complete"]:
        change = rows[-1]["yoy_pct"] if name == "jp_inventory" else info.get("yoy_pct")
        lines.append(f"전년 동기 대비 {change:+.1f}%입니다." if change is not None else "비교할 전년 동기 실적이 없습니다.")
    if name == "kr_abs_exports":
        lines.append(result["caution"])
    if info.get("annual_source_url") and not monthly and info.get("annual_matches_months") is not False:
        lines.extend(citation for citation in result["citations"] if info["annual_source_url"] in citation)
    else:
        lines.extend(result["citations"])
    return "\n".join(lines)


def _shipments(turn, start, end):
    period = start if start == end else f"{start}..{end}"
    if not any(row["period"].split()[0] == period for row in series.shipments_latest()):
        return f"{period}의 일본 가정용 룸에어컨 출하 대수와 전년비는 저장된 JEMA 월보에서 확인할 수 없습니다."
    # 과거에 묻지 않은 최신 생산·판매 정보가 섞이지 않도록, 대응하는 공업회 집계만 표시한다.
    report = turn.call("observed_signals")
    row = next((row for row in report.get("shipments_latest", []) if row["period"].split()[0] == period), None)
    if row is None:
        return f"{period}의 JEMA 출하 자료를 확인할 수 없습니다."
    ratio = row["yoy_ratio_pct"]
    comparator = "전년 동월" if start == end else "전년 동기"
    answer = (f"{period} 일본 가정용 룸에어컨 국내 출하는 {num(row['units_thousand'] * 1000, 0)}대입니다. "
              f"{comparator}의 {ratio:.1f}%이며, 증감률은 {ratio - 100:+.1f}%입니다.")
    return answer + turn.citations(["E-JP-013"])


def historical_answer(turn, question, forecast_year):
    foreign = "|".join(country[1] for country in COUNTRIES.values() if country[0] not in ("Japan", "World"))
    if re.search(rf"(?:{foreign}|한국|미국|대만|브라질|러시아)(?:의|산|에서|\s*내)?\s*(?:가정용\s*)?(?:에어컨\s*)?(?:제조사\s*)?(?:생산|판매|재고)", question):
        return "국가별 생산·판매·월말 재고 중 이 조회에서 확인할 수 있는 것은 일본 내 제조사 통계입니다. 요청하신 국가의 제조사 실적은 제공되지 않습니다."
    years = list(dict.fromkeys(re.findall(YEAR, question)))
    metrics = [name for word, name in METRICS.items() if word in question]
    if re.search(r"전망|예측|예상|시나리오|판정|판단|재생|공급|발주|주문|선구매|반동|기준선", question):
        return None
    if "jema_shipments" in metrics:
        if re.search(r"출하액|금액|매출|몇\s*엔|가격", question):
            return "이 JEMA 출하 조회에서는 대수와 전년 동기 대비 비율을 제공합니다. 요청한 금액은 확인할 수 없습니다."
        if re.search(r"ABS|롯데|등급|납품|kW|㎾|벽걸이|특정|업체별|회사별|모델별|브랜드별", question, re.I):
            return "저장된 JEMA 출하 통계는 일본 가정용 룸에어컨 전체 집계입니다. 요청한 품목·등급·업체별 출하는 확인할 수 없습니다."
        if len(metrics) == 1 and re.search(rf"{foreign}|한국|미국|대만|브라질|러시아", question):
            return "저장된 JEMA 출하 통계는 일본 국내 전체 집계입니다. 요청한 국가별 출하는 확인할 수 없습니다."
    if not years:
        if metrics == ["jema_shipments"]:
            if re.search(r"\d\s*월|분기|연도|누계|누적|작년|올해|지난해|이번\s*달|지난\s*달", question):
                return "JEMA 출하 실적을 조회할 연도와 월을 알려 주세요."
            date = next((r["period"].split()[0] for r in series.shipments_latest() if "(month)" in r["period"]), None)
            if date:
                return _shipments(turn, date, date)
        return None
    if any(year >= forecast_year for year in years) and "jema_shipments" not in metrics:
        return None
    signals = re.search(r"평년|지수", question) or (not metrics and re.search(r"시장|현황|상태|상황|동향|관측", question))
    if signals:
        if not MONTH.search(question) and not re.search(YEAR + r"\s*[-./]\s*\d{1,2}", question):
            return f"시장 현황과 평년 대비 지수는 실적월을 기준으로 집계합니다. {', '.join(years)}년 중 확인할 기준월을 알려 주세요."
        return None
    if not metrics:
        return None
    if len(years) != 1:
        return "조회할 기간을 한 연도 또는 한 연도 안의 시작월과 종료월로 지정해 주세요."
    if re.search(r"당시|시점|까지|이전", question) and re.search(r"(?:발표|공개|공표)(?:된|됐|되었|된\s*자료)|알\s*수\s*있었", question):
        return "저장된 기간은 실적의 귀속월입니다. 해당 날짜에 이미 공표됐는지는 발표 당시 자료를 확인해야 합니다."
    if re.search(r"달러|금액|수출액|수입액|매출액", question):
        return "월별 조회가 제공하는 것은 에어컨 수량(대)과 한국 ABS 수출 순중량(kg)입니다. 요청하신 금액은 이 조회에서 확인할 수 없습니다."
    if ("jp_imports" in metrics and re.search(r"ABS\s*수입", question, re.I)) or (
        "kr_abs_exports" in metrics and re.search(r"에어컨\s*수출|일본(?:의|에서)\s*ABS\s*수출|PC\s*수출", question, re.I)):
        return "저장된 월별 무역 시계열은 일본의 에어컨 수입과 한국의 ABS 수출입니다. 요청하신 품목과 무역 방향을 확인해 주세요."
    if "kr_abs_exports" in metrics or "jp_imports" in metrics:
        origin = rf"(?:일본|{foreign}|대만|브라질|러시아)"
        if "kr_abs_exports" in metrics and re.search(origin + r"(?:의|에서)\s*(?:대\S+\s*)?(?:ABS\s*)?수출", question, re.I):
            return "이 자료의 수출 신고국은 한국입니다. 요청하신 다른 신고국의 ABS 수출 실적은 확인할 수 없습니다."
        for place in DESTINATION.findall(question):
            if place not in ("한국", "세계", "전세계", "기준", "단위", "월별", "국가별", "연도별") and not any(re.fullmatch(pattern, place) for pattern in COUNTRIES):
                return f"요청하신 '{place}'의 무역 상대국을 조회 대상에 연결할 수 없습니다. 확인 가능한 상대국을 명시해 주세요."
    outputs = []
    for start, end in _periods(question, years[0]):
        for name in metrics:
            if name == "jema_shipments":
                outputs.append(_shipments(turn, start, end))
                continue
            for partner, label in _partners(name, question):
                result = turn.call("lookup_series", series_name=name, start=start, end=end, partner=partner)
                outputs.append(_describe(result, label, "월별" in question or "매월" in question, bool(YOY.search(question))))
    return "\n\n".join(outputs)

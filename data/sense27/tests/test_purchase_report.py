"""대화에서 확인한 조건·판정·출처가 구매 검토 보고서까지 유지되는지 검사한다."""
from io import BytesIO
import json

import pytest

from sense27.agent_app import Conversation
from sense27.judgment_reason import reason_lines
from sense27.report_data import build_report
from sense27.report_pdf import build_report_pdf


CURRENT = "발주시차 두 달이면 지금 일본향 ABS 공급 준비를 앞당겨야 하나요?"
WIDER_BAND = "판정 폭을 15%로 바꾸면 지금 발주는?"
HISTORICAL = "2026년 3월 실적 기준, 발주시차 두 달이면 발주 판정은?"


def pdf_text(report):
    from pypdf import PdfReader

    pages = PdfReader(BytesIO(build_report_pdf(report))).pages
    return "".join("".join(page.extract_text().split()) for page in pages)


@pytest.mark.parametrize(("questions", "band"), [([CURRENT], 10), ([CURRENT, WIDER_BAND], 15), ([HISTORICAL], 10)])
def test_report_uses_this_turns_cutoff_decision_order_month_and_band(questions, band):
    chat = Conversation()
    for question in questions:
        reply = chat.ask(question)
    result, = [t["result"] for t in reply["trace"] if t["tool"] == "judge_now"]
    report = build_report(question, reply)
    assert report["question"] == question
    assert result["decision"]["now"] in report["decision"]
    assert result["as_of"]["production"] in report["as_of"]
    body = json.dumps({k: report[k] for k in ("decision", "summary", "sections", "tables")}, ensure_ascii=False)
    assert result["order_month"] in body and f"{band}%" in body
    assert "오프라인" in report["provider"] and "Claude" not in report["provider"]
    sections = {s["title"]: s["items"] for s in report["sections"]}
    assert sections["판단 이유"] == reason_lines(result)
    row = result["scenarios"][0]
    assert f"대상 생산 기간 {row['window_start']}~{row['window_end']} · 세 달 평균 생산지수" in sections["적용한 발주 조건"]


def test_report_sources_are_grounded_in_the_selected_turn():
    reply = Conversation().ask(CURRENT)
    report = build_report(CURRENT, reply)
    cards = {c["id"]: c for t in reply["trace"] for c in t["result"].get("cards", [])}
    cited = {s["id"]: s["url"] for s in report["sources"] if s["id"] in cards}
    assert cited
    assert all(url == cards[card_id]["url"] for card_id, url in cited.items())
    allowed_ids = set(cards) | {card_id for t in reply["trace"] for card_id in t["result"].get("evidence", [])}
    assert {s["id"] for s in report["sources"]} <= allowed_ids


def test_report_uses_actual_provider_even_when_claude_was_selected():
    reply = Conversation().ask(CURRENT)
    reply["note"] = "Claude 연결 오류로 오프라인으로 답합니다."
    report = build_report(CURRENT, reply, model="requested-claude-model")
    assert "오프라인" in report["provider"] and "requested-claude-model" not in report["provider"]
    reply.update(provider="anthropic", model="served-model", note="")
    for requested in (None, "requested-claude-model"):
        assert build_report(CURRENT, reply, model=requested)["provider"] == "Claude API · served-model"


def test_request_for_procurement_report_waits_for_lead_then_uses_returned_judgment():
    chat = Conversation()
    question = "구매 검토 보고서를 작성해 줘"
    reply = chat.ask(question)
    assert "발주시차" in reply["answer"]
    assert not any(t["result"].get("decision", {}).get("now") for t in reply["trace"])
    report = build_report(question, reply)
    assert not report["decision"]
    resolved = chat.ask("두 달")
    result, = [t["result"] for t in resolved["trace"] if t["tool"] == "judge_now"]
    assert result["lead_months"] == 2
    assert result["decision"]["now"] in build_report("두 달", resolved)["decision"]


def test_supply_briefing_without_order_judgment_does_not_invent_one():
    question = "수급 브리핑"
    reply = Conversation().ask(question)
    assert any(t["tool"] == "observed_signals" for t in reply["trace"])
    assert not any(t["tool"] == "judge_now" for t in reply["trace"])
    report = build_report(question, reply)
    assert not report["decision"]
    assert "판단 이유" not in [s["title"] for s in report["sections"]]


def test_why_followup_report_uses_the_current_decision_and_reason():
    chat = Conversation(provider="offline")
    chat.ask(CURRENT)
    chat.ask(WIDER_BAND)
    question = "그 판단의 이유는 무엇인가요?"
    reply = chat.ask(question)
    result, = [c["result"] for c in reply["trace"] if c["tool"] == "judge_now"]
    report = build_report(question, reply)
    assert report["decision"] == result["decision"]["now"] == "유지"
    assert f"{result['order_month']} 발주 판정은 유지" in report["summary"]
    assert report["sections"][0] == {"title": "판단 이유", "items": reason_lines(result)}
    question = "반대 근거를 보여 주세요."
    report = build_report(question, chat.ask(question))
    assert not report["decision"] and all(s["title"] != "판단 이유" for s in report["sections"])


def test_old_order_turn_without_window_fields_skips_the_period():
    reply = Conversation(provider="offline").ask(CURRENT)
    reply.pop("judgment_view")
    result, = [c["result"] for c in reply["trace"] if c["tool"] == "judge_now"]
    for row in result["scenarios"]:
        del row["window_start"], row["window_end"]
    report = build_report(CURRENT, reply)
    assert report["decision"] == result["decision"]["now"]
    assert "대상생산기간" not in pdf_text(report)
    assert not any(s["title"] == "생산 구간 확인" for s in report["sections"])


def test_different_returned_windows_are_attributed_to_the_matching_scenarios():
    reply = Conversation(provider="offline").ask(CURRENT)
    result, = [c["result"] for c in reply["trace"] if c["tool"] == "judge_now"]
    first, *others = result["scenarios"]
    first.update(window_start="2027-04", window_end="2027-06")
    report = build_report(CURRENT, reply)
    sections = {s["title"]: s["items"] for s in report["sections"]}
    assert sections["판단 이유"] == reason_lines(result)
    windows = [item for item in sections["적용한 발주 조건"] if "대상 생산 기간" in item]
    assert windows == [
        f"{first['label']} · 대상 생산 기간 2027-04~2027-06 · 세 달 평균 생산지수",
        "·".join(r["label"] for r in others) + " · 대상 생산 기간 2027-01~2027-03 · 세 달 평균 생산지수",
    ]


def test_downloadable_pdf_preserves_korean_paginated_rows_and_http_source_links():
    from pypdf import PdfReader

    report = build_report(CURRENT, Conversation().ask(CURRENT))
    report["tables"] = [{"title": "납품 검토", "columns": ["행", "담당 부서"],
                         "rows": [[f"검토-{n:03d}", "구매팀"] for n in range(150)]}]
    safe_url = "https://example.org/source"
    report["sources"] = [
        {"id": f"E-{n}", "title": "원문 エアコン出荷", "publisher": "기관", "period": "검증용", "url": url}
        for n, url in enumerate((safe_url, "javascript:alert(1)", "file:///etc/passwd"))
    ]
    payload = build_report_pdf(report)
    assert isinstance(payload, bytes) and payload.startswith(b"%PDF-")
    reader = PdfReader(BytesIO(payload))
    assert len(reader.pages) > 1
    text = "\n".join(page.extract_text() for page in reader.pages)
    assert "구매팀" in text and "검토-000" in text and "검토-149" in text
    assert "앞당김" in text and "오프라인" in text and "エアコン出荷" in text
    links = [annotation.get_object().get("/A", {}).get("/URI")
             for page in reader.pages for annotation in page.get("/Annots", [])]
    assert safe_url in links
    assert all(not link or link.startswith(("http://", "https://")) for link in links)


@pytest.mark.parametrize("saved_turn", [False, True], ids=["current", "prior-report-format"])
def test_auxiliary_judgment_never_becomes_a_purchase_decision(saved_turn):
    chat = Conversation()
    for question in (CURRENT, WIDER_BAND, "빠른 반동 시나리오의 늘어나는 물량 중 일본 내 생산 몫을 0.269로 바꾸면?"):
        chat.ask(question)

    def report_for(question):
        reply = chat.ask(question)
        judge, = [t["result"] for t in reply["trace"] if t["tool"] == "judge_now"]
        if saved_turn:
            reply.pop("judgment_view")
        report = build_report(question, reply)
        return judge, report, pdf_text(report)

    judge, report, text = report_for("B 시나리오의 반동은 언제 시작되나요?")
    assert judge["decision"]["now"] == "앞당김" and not report["decision"] and not report["actions"]
    assert "4월부터빠른반동·2027-04" in text and "첫실적공표월·2027-06" in text
    assert all(s not in text for s in ("시나리오별발주판단", "123.6", "공급사와납기", "후속검토항목", "판단이유"))

    judge, report, text = report_for("어느 시나리오에 가장 가까운가요?")
    assert judge["decision"]["now"] == "유지" and not report["decision"] and not report["actions"]
    assert "4개시나리오를서로구분할수없습니다" in text and "2027-06" in text
    assert "관측으로좁혀짐" in text and "구분불가" in text and "시나리오별발주판단" not in text

    _, report, text = report_for("지금 발주 판정은?")
    assert report["decision"] == "유지" and "평균지수는112.7" in text and "후속검토항목" in text
    _, report, text = report_for("어느 시나리오에 가장 가까운가요? 지금 발주 판정은?")
    assert report["decision"] == "유지" and "현재판별상태" in text and "시나리오별발주판단" in text


@pytest.mark.parametrize("wide", [False, True])
def test_reduction_report_has_first_month_definition_and_last_checked_order(wide):
    chat = Conversation()
    chat.ask(CURRENT)
    if wide:
        chat.ask(WIDER_BAND)
    question = "그럼 언제부터 줄여야 하나요?"
    reply = chat.ask(question)
    rows = next(c["result"]["scenarios"] for c in reply["trace"] if c["tool"] == "judge_now")
    report = build_report(question, reply)
    text = pdf_text(report)
    assert "생산3개월평균지수가축소기준선이하가되는첫발주월" in text and "발주시차2개월" in text
    assert all(s["path_end"] in text and s["reduce_checked_until"] in text for s in rows)
    assert report["tables"][0]["rows"] == [[s["label"], s["reduce_order_from"] or "계산 기간에 없음"] for s in rows]
    assert not report["decision"] and not report["actions"]
    assert ("모든시나리오에서계산기간에축소를시작할발주월이없습니다" if wide else "2027-03") in text


@pytest.mark.parametrize(("band", "decision", "high", "low"), [
    ("12.705154", "앞당김", "112.705154", "87.294846"),
    ("12.705155", "유지", "112.705155", "87.294845"),
])
def test_pdf_boundary_uses_unrounded_threshold_and_explains_display(band, decision, high, low):
    question = f"발주시차 두 달, 판정 폭 {band}%면 지금 발주 판정은?"
    report = build_report(question, Conversation().ask(question))
    text = pdf_text(report)
    assert report["decision"] == decision
    assert f"판정폭{band}%·앞당김기준{high}이상·축소기준{low}이하" in text
    assert "평균지수는112.7" in text and "판정에는반올림전값을사용합니다" in text


def test_deferred_report_names_missing_observations_order_month_and_window():
    question = "2025년 8월 실적 기준, 발주시차 두 달이면 발주 판정은?"
    report = build_report(question, Conversation().ask(question))
    text = pdf_text(report)
    assert not report["decision"] and not report["actions"]
    assert "판정보류" in text and "계산불가" in text and "계산기간에없음" not in text
    assert "남은선구매기간의시장초과율" in text and "늘어나는물량중일본내생산이맡는몫" in text
    assert "2025-10발주판정은판정보류" in text
    assert "2025-12~2026-02" not in text and "석달의생산구간을확인할수없습니다" in text
    assert "판단이유" not in text


def test_split_purchase_decision_has_followup_checks():
    question = "발주시차 세 달, 판정 폭 8%면 지금 발주 판정은?"
    report = build_report(question, Conversation().ask(question))
    text = pdf_text(report)
    assert report["decision"] == "갈림"
    assert "후속검토항목" in text and "판정이갈린조건과실제조달시차를확인합니다" in text
    assert "실행사항" not in text and "발주확정시점을정합니다" not in text

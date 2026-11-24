"""대화에서 확인한 조건·판정·출처가 구매 검토 보고서까지 유지되는지 검사한다."""
from io import BytesIO
import json

import pytest

from sense27.agent_app import Conversation
from sense27.report_data import build_report


CURRENT = "발주시차 두 달이면 지금 일본향 ABS 공급 준비를 앞당겨야 하나요?"
WIDER_BAND = "판정 폭을 15%로 바꾸면 지금 발주는?"
HISTORICAL = "2026년 3월 실적 기준, 발주시차 두 달이면 발주 판정은?"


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


def test_downloadable_pdf_preserves_korean_paginated_rows_and_http_source_links():
    from pypdf import PdfReader
    from sense27.report_pdf import build_report_pdf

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

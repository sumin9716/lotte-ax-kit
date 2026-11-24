"""오프라인 판정 화면의 대화, 수치 표시와 근거 링크를 검사한다."""
import re
from pathlib import Path

from streamlit.testing.v1 import AppTest

from sense27 import agent_views, evidence, tools
from sense27.agent_app import Conversation


APP = Path(__file__).resolve().parents[1] / "ui" / "app.py"
QUESTIONS = (
    "발주시차가 두 달이면 지금 일본향 ABS 공급 준비를 앞당겨야 하나요?",
    "판정 폭을 15%로 바꾸면 지금 발주는?",
    "반대 근거를 보여 주세요.",
)


def ask(app, question):
    app.chat_input[0].set_value(question).run()
    assert not app.exception and not app.error
    return app.chat_message[-1]


def test_all_evidence_cards_have_literal_ranges_in_answer_and_sources():
    cards = evidence.load_evidence()
    app = AppTest.from_file(str(APP)).run()
    msg = ask(app, " ".join(card["id"] for card in cards))
    text = msg.markdown[0].value
    panel = next(e for e in msg.expander if "출처" in e.label)
    for card in cards:
        assert card["id"] in text
        assert any(card["id"] in caption.value for caption in panel.caption)
    for body in [text, *(m.value for m in panel.markdown), *(c.value for c in panel.caption)]:
        assert not re.search(r"(?<!\\)~", body), body
    for fragment in (r"2023\~2025", r"1.04\~1.21", r"2022\~2025", r"9\~12월"):
        assert fragment in text


def test_card_markdown_symbols_are_literal_and_source_link_survives(monkeypatch):
    cards = evidence.load_evidence()
    card = next(c for c in cards if c["id"] == "E-JP-304")
    raw = "가격 $10$ *중요* 기준_A ~ B"
    literal = r"가격 \$10\$ \*중요\* 기준\_A \~ B"
    for field, label in (("claim_ko", "주장"), ("period", "기간"), ("notes", "해설"),
                         ("source_title", "제목"), ("publisher", "발행처")):
        card[field] = f"{label} {raw}"
    card["url"] = "https://example.org/a_b?x=1&y=2"
    monkeypatch.setattr(evidence, "load_evidence", lambda: cards)
    msg = ask(AppTest.from_file(str(APP)).run(), "다이킨도 2027년 반동을 예상하나요?")
    answer = msg.markdown[0].value
    assert "주장 " + literal in answer and "해설 " + literal in answer
    assert "발행처 " + literal in answer
    panel = next(e for e in msg.expander if "출처" in e.label)
    assert any("주장 " + literal in m.value for m in panel.markdown)
    for label in ("기간", "제목", "발행처"):
        assert any(f"{label} {literal}" in c.value for c in panel.caption)
    assert f"[원문](<{card['url']}>)" in answer


def test_demo_preview_history_sidebar_and_reset():
    app = AppTest.from_file(str(APP)).run()
    for question, decision, rule in zip(QUESTIONS[:2], ("앞당김", "유지"),
                                        ("판정 폭 10%, 110 이상이면 앞당김", "판정 폭 15%, 115 이상이면 앞당김")):
        msg = ask(app, question)
        text = msg.markdown[0].value
        assert f"**{decision}**" in text.splitlines()[0] and "**112.7**" in text.splitlines()[0]
        assert rule in text.splitlines()[0]
        assert ("사용자 가정" in text) == (question == QUESTIONS[1])
        assert text.count("| 112.7 |") == 4 and "반올림 전" in text
        assert "반대 근거" not in text and all(not e.proto.expanded for e in msg.expander)
        for frame in msg.dataframe:
            assert "판정 구간 지수" not in frame.value.columns
            assert not frame.value.isna().any().any()
    next(b for b in app.button if b.label == "판단의 반대 근거").click().run()
    assert not app.exception
    msg = app.chat_message[-1]
    assert re.findall(r"E-JP-\d+", msg.markdown[0].value) == ["E-JP-023", "E-JP-024"]
    assert msg.markdown[0].value.count("[원문](") == 2
    panel = next(e for e in msg.expander if "출처" in e.label)
    assert sum(c.value.startswith("E-JP-") for c in panel.caption) == 10
    assert len(app.chat_message) == 2
    history = next(w for w in app.sidebar.selectbox if w.label == "대화 기록")
    history.set_value(0).run()
    assert "**앞당김**" in app.chat_message[-1].markdown[0].value
    msg = ask(app, "판정 폭 15%면?")
    assert "**유지**" in msg.markdown[0].value
    next(b for b in app.button if b.label == "새 대화").click().run()
    assert not app.chat_message
    msg = ask(app, "지금 공급 준비를 앞당겨야 하나요?")
    assert "발주시차가 필요" in msg.markdown[0].value


def test_index_display_keeps_decision_when_rounding_meets_threshold():
    result = tools.judge_now(lead_months=2)
    for row in result["scenarios"]:
        row.update(window_index=109.96, action_now="유지", reduce_order_from=None)
    result["decision"]["now"] = "유지"
    body = agent_views.judge(result)
    assert body.count("| 110.0 | 유지 | 계산 기간에 없음 |") == len(result["scenarios"])
    assert "반올림 전" in body
    assert result["scenarios"][0]["window_index"] == 109.96


def test_different_scenario_bands_are_shown_in_rows():
    result = tools.judge_now(lead_months=2)
    for row, band, threshold in zip(result["scenarios"], (8, 12, 8, 12), (108, 112, 108, 112)):
        row.update(band_pct=band, advance_threshold=threshold)
    body = agent_views.judge_overview(result)
    assert "판정 폭" not in body.splitlines()[0]
    assert "| 판정 폭 | 앞당김 기준선 |" in body
    for row in result["scenarios"]:
        line = next(line for line in body.splitlines() if line.startswith(f"| {row['label']} |"))
        assert f"| {row['band_pct']}% | {row['advance_threshold']} |" in line


def test_band_change_uses_destination_and_preserves_lead():
    chat = Conversation()
    chat.ask(QUESTIONS[0])
    for question, value, decision in (
        ("판정 폭을 10%에서 15%로 바꾸면 지금 발주는?", 15, "유지"),
        ("판정 폭을 15%에서 10%로 바꾸면?", 10, "앞당김"),
    ):
        reply = chat.ask(question)
        call = next(t for t in reply["trace"] if t["tool"] == "judge_now")
        assert call["args"] == {"lead_months": 2, "changes": [{"param": "band_pct", "op": "set", "value": value}]}
        assert call["result"]["decision"]["now"] == decision

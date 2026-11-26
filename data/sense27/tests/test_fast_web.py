"""FastAPI 전체 페이지와 HTMX 부분 갱신이 같은 대화·근거·보고서를 사용하는지 검증한다."""
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path

import pytest


HX = {"HX-Request": "true"}
BASE = "발주시차가 두 달이면 지금 일본향 ABS 공급 준비를 앞당겨야 하나요?"
FOLLOWUP = "판정 폭을 15%로 바꾸면 지금 발주는?"
COUNTER = "반대 근거를 보여 주세요."


class Page(HTMLParser):
    """브라우저에 실제로 전달한 입력값, 링크와 표 셀을 읽는다."""

    def __init__(self, response):
        super().__init__()
        assert response.status_code == 200, response.text
        self.elements = []
        self.rows = []
        self._row = self._cell = None
        self.feed(response.text)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.elements.append((tag, dict(attrs)))
        if tag == "tr":
            self._row = []
        elif tag in {"th", "td"} and self._row is not None:
            self._cell = []

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)

    def handle_endtag(self, tag):
        if tag in {"th", "td"} and self._cell is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        if tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None

    def attributes(self, tag, name):
        return [attrs[name] for t, attrs in self.elements if t == tag and name in attrs]

    def token(self):
        return next(attrs["value"] for tag, attrs in self.elements
                    if tag == "input" and attrs.get("name") == "request_token")

    def recommendations(self):
        return [attrs["value"] for tag, attrs in self.elements
                if tag == "input" and attrs.get("name") == "question"]


@pytest.fixture
def client_factory(monkeypatch, tmp_path):
    pytest.importorskip("fastapi", minversion="0.115")
    for module in ("httpx", "jinja2", "python_multipart", "dotenv", "reportlab"):
        pytest.importorskip(module, reason="FastAPI 웹 앱 테스트 선택 의존성")
    from fastapi.testclient import TestClient
    from sense27 import claude_config

    monkeypatch.setattr(claude_config, "PROJECT", tmp_path)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from web.app import app

    return lambda: TestClient(app, base_url="http://localhost")


def open_japan(client):
    client.get("/")
    client.post("/market", data={"market": "일본"})
    client.post("/product", data={"product": "가정용 에어컨"})
    return Page(client.post("/mode", data={"mode": "offline"}))


def ask(client, page, question):
    return client.post("/ask", data={"question": question, "request_token": page.token()}, headers=HX)


def assert_no_report(client, turn):
    response = client.get(f"/report/{turn}.pdf")
    assert 400 <= response.status_code < 500
    assert not response.content.startswith(b"%PDF-")


def test_progressive_navigation_and_country_product_gate(client_factory):
    with client_factory() as client:
        home = Page(client.get("/"))
        assert home.attributes("html", "lang") == ["ko"]
        assert "/ask" not in home.attributes("form", "action")
        asset = next(url for url in home.attributes("script", "src") if "htmx" in url)
        assert asset.startswith("/") and client.get(asset).status_code == 200

        fragment = Page(client.post("/market", data={"market": "일본"}, headers=HX))
        assert fragment.elements[0][0] == "main"
        assert fragment.attributes("main", "id") == ["workspace"]
        assert not any(tag == "html" for tag, _ in fragment.elements)
        assert "/ask" not in fragment.attributes("form", "action")

        ready = Page(client.post("/product", data={"product": "가정용 에어컨"}))
        assert ready.attributes("html", "lang") == ["ko"] and ready.token()
        assert "/ask" in ready.attributes("form", "action")

        client.post("/market", data={"market": "미국"}, headers=HX)
        pending = client.post("/product", data={"product": "가정용 에어컨"}, headers=HX)
        assert "준비 중" in pending.text and "/ask" not in Page(pending).attributes("form", "action")
        assert ask(client, ready, BASE).status_code < 500
        assert_no_report(client, 0)
        country_only = Page(client.post("/market", data={"market": "일본"}, headers=HX))
        assert "/ask" not in country_only.attributes("form", "action")
        client.post("/product", data={"product": "가정용 에어컨"})
        assert_no_report(client, 0)


def test_followup_comparison_historical_pdf_and_evidence(client_factory):
    PdfReader = pytest.importorskip("pypdf").PdfReader

    with client_factory() as client:
        ready = open_japan(client)
        assert ready.recommendations()[0] == BASE and FOLLOWUP not in ready.recommendations()
        first = Page(ask(client, ready, BASE))
        assert first.recommendations()[0] == FOLLOWUP
        assert ask(client, ready, BASE).status_code < 500  # 같은 양식의 재전송
        assert_no_report(client, 1)
        assert "/report/0.pdf" in first.attributes("a", "href")

        second = Page(ask(client, first, FOLLOWUP))
        assert second.recommendations()[0] == COUNTER and FOLLOWUP not in second.recommendations()
        assert ["앞당김 기준선", "110", "115"] in second.rows
        assert ["3개월 평균 생산지수", "112.7", "112.7"] in second.rows
        assert ["ABS 공급 준비", "앞당김", "유지"] in second.rows
        prior = Page(client.get("/turn/0", headers=HX))
        assert prior.recommendations() == second.recommendations()
        assert ["ABS 공급 준비", "앞당김", "유지"] not in prior.rows
        assert "/report/0.pdf" in prior.attributes("a", "href")
        restored = Page(client.get("/turn/1", headers=HX))
        assert ["ABS 공급 준비", "앞당김", "유지"] in restored.rows

        for index, decision in enumerate(("앞당김", "유지")):
            response = client.get(f"/report/{index}.pdf")
            assert response.status_code == 200 and response.headers["content-type"] == "application/pdf"
            pages = PdfReader(BytesIO(response.content)).pages
            text = "".join("".join(page.extract_text().split()) for page in pages)
            assert "발주판정은" + decision in text

        counter_response = ask(client, restored, COUNTER)
        assert "E-JP-024" in counter_response.text
        counter = Page(counter_response)
        assert "https://www.nippon.com/ja/articles/-/54250" in counter.attributes("a", "href")
        assert ["ABS 공급 준비", "앞당김", "유지"] not in counter.rows
        assert "/overview" in counter.attributes("a", "href")
        overview = Page(client.get("/overview", headers=HX))
        assert all(f"/turn/{n}" in overview.attributes("a", "href") for n in range(3))
        assert "/report/1.pdf" not in overview.attributes("a", "href")
        restored = Page(client.get("/turn/1", headers=HX))
        assert ["앞당김 기준선", "110", "115"] in restored.rows
        assert "/report/1.pdf" in restored.attributes("a", "href")


def test_production_scope_and_monthly_scenario_table(client_factory):
    from sense27 import tools

    with client_factory() as client:
        ready = open_japan(client)
        overview = client.get("/overview")
        observed = tools.observed_signals()
        assert f"{observed['as_of']['production']} 생산 실적 기준" in overview.text
        assert "평년 같은 기간 = 100" in overview.text
        assert "4.0kW 이하 분리형 에어컨 실내기" in overview.text
        prompt = next(q for q in ready.attributes("input", "value") if "시나리오별로" in q)
        result = Page(ask(client, ready, prompt))
        computed = tools.compare_scenarios()
        paths = computed["scenarios"]
        assert len(paths) == 4 and len(computed["months"]) == 12
        assert ["생산월", *(s["label"] for s in paths)] in result.rows
        expected = [[month, *(f"{s['production'][i]:,.0f}" for s in paths)] for i, month in enumerate(computed["months"])]
        actual = [row for row in result.rows if row[0] in computed["months"]]
        assert actual == expected


def test_claude_mode_shows_served_model_and_offline_fallback(client_factory, monkeypatch):
    pytest.importorskip("anthropic")
    from test_agent_judgment_followups import model_requesting

    sdk = model_requesting("judge_now", {"lead_months": 2})
    tool_message, final_message = sdk.messages.create.side_effect
    final_message.model = "served-test-model"
    sdk.messages.create.side_effect = [tool_message, final_message, RuntimeError("test provider unavailable")]
    monkeypatch.setattr("anthropic.Anthropic", lambda **kwargs: sdk)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "unit-test-placeholder")
    monkeypatch.setenv("ANTHROPIC_MODEL", "requested-test-model")
    with client_factory() as client:
        open_japan(client)
        ready = Page(client.post("/mode", data={"mode": "anthropic"}, headers=HX))
        online = ask(client, ready, BASE)
        assert "Claude API 응답 · served-test-model" in online.text
        assert sdk.messages.create.call_count == 2
        assert sdk.messages.create.call_args.kwargs["model"] == "requested-test-model"
        fallback = ask(client, Page(online), FOLLOWUP)
        assert "오프라인 분석" in fallback.text and "오프라인으로 답합니다" in fallback.text
        assert sdk.messages.create.call_count == 3
        assert "served-test-model" not in fallback.text
        assert "Claude API 응답" not in fallback.text
        assert ["ABS 공급 준비", "앞당김", "유지"] in Page(fallback).rows


def test_reports_belong_to_the_active_workspace_and_session(client_factory):
    with client_factory() as owner, client_factory() as visitor:
        ask(owner, open_japan(owner), BASE).raise_for_status()
        open_japan(visitor)
        assert_no_report(visitor, 0)
        assert 400 <= visitor.get("/turn/0", headers=HX).status_code < 500
        owner.post("/product", data={"product": "냉장고"}, headers=HX)
        assert_no_report(owner, 0)
        restored = Page(owner.post("/product", data={"product": "가정용 에어컨"}, headers=HX))
        assert owner.get("/report/0.pdf").content.startswith(b"%PDF-")
        reset = Page(owner.post("/reset", data={"request_token": restored.token()}, headers=HX))
        assert_no_report(owner, 0)
        after = Page(ask(owner, reset, BASE))
        assert "/report/1.pdf" in after.attributes("a", "href")
        assert_no_report(owner, 0)
        assert owner.get("/report/1.pdf").content.startswith(b"%PDF-")

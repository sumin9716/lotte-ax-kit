"""국가와 품목의 조합별로 일본 가정용 에어컨 분석과 대화를 격리하는지 검사한다."""


def assert_workspace_hidden(app):
    assert not app.exception and not app.error
    assert not app.chat_input and not app.chat_message and not app.get("download_button")
    assert not any(w.key == "sense27_japan_workflow" for w in app.radio)
    assert not any(w.label in {"대화 기록", "응답 방식"} for w in app.sidebar.selectbox)
    assert not any(b.label == "최근 시장 신호" for b in app.sidebar.button)
    assert not any("혼합 전망" in e.label for e in app.expander)


def test_landing_requires_country_then_product_before_opening_japan(world_app):
    app = world_app
    market = app.selectbox(key="sense27_market")
    assert market.label == "국가·지역" and market.value is None
    assert {"일본", "미국", "대한민국", "독일"} <= set(market.options)
    assert any(t.value == "글로벌 시장 분석" for t in app.title)
    assert_workspace_hidden(app)
    assert not any(b.label == "일본 분석 열기" for b in app.button)
    assert not any(s.key == "sense27_product" and not s.disabled for s in app.selectbox)
    market.set_value("일본").run()
    assert_workspace_hidden(app)
    product = app.selectbox(key="sense27_product")
    assert product.label == "분석 품목" and product.value is None
    assert {"가정용 에어컨", "냉장고", "세탁기"} <= set(product.options)
    assert "sense27_sessions" not in app.session_state
    product.set_value("가정용 에어컨").run()
    assert app.chat_input and any(b.label == "최근 시장 신호" for b in app.sidebar.button)
    assert next(w for w in app.sidebar.selectbox if w.label == "응답 방식").value == "오프라인"
    app.selectbox(key="sense27_market").set_value(None).run()
    assert_workspace_hidden(app)
    app.selectbox(key="sense27_market").set_value("일본").run()
    assert app.selectbox(key="sense27_product").value is None
    assert_workspace_hidden(app)


def test_configured_japan_shows_requested_and_served_claude_models(world_app, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    client = Mock()
    client.messages.create.side_effect = [
        SimpleNamespace(model="served-opus", content=[SimpleNamespace(
            type="tool_use", name="judge_now", id="toolu_test", input={"lead_months": 2})], stop_reason="tool_use"),
        SimpleNamespace(model="served-opus", content=[], stop_reason="end_turn"),
    ]
    monkeypatch.setattr("anthropic.Anthropic", Mock(return_value=client))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-only-placeholder")
    monkeypatch.setenv("ANTHROPIC_MODEL", "claude-ui-test")
    app = world_app.selectbox(key="sense27_market").set_value("일본").run()
    assert_workspace_hidden(app)
    app.selectbox(key="sense27_product").set_value("가정용 에어컨").run()
    assert not app.exception and not app.chat_message
    assert next(w for w in app.sidebar.selectbox if w.label == "응답 방식").value == "Claude"
    model = next(w for w in app.sidebar.text_input if w.label == "모델명")
    assert model.value == "claude-ui-test" or "claude-ui-test" in model.placeholder
    client.messages.create.assert_not_called()
    app.chat_input[0].set_value("발주시차 2개월이면 지금 발주 판정은?").run()
    assert not app.exception and client.messages.create.call_args.kwargs["model"] == "claude-ui-test"
    assert any("Claude API" in c.value and "served-opus" in c.value for c in app.chat_message[-1].caption)


def test_unavailable_country_product_pairs_offer_no_japan_tools(world_app):
    app = world_app
    for country in ("일본", "대한민국", "미국", "독일"):
        app.selectbox(key="sense27_market").set_value(country).run()
        assert app.selectbox(key="sense27_market").value == country
        product = app.selectbox(key="sense27_product")
        assert product.value is None
        assert_workspace_hidden(app)
        for name in product.options:
            if (country, name) == ("일본", "가정용 에어컨"):
                continue
            app.selectbox(key="sense27_product").set_value(name).run()
            assert_workspace_hidden(app)
            assert "sense27_sessions" not in app.session_state
            assert any("준비 중" in message.value for message in app.info)


def test_home_evidence_search_and_scenario_comparison_use_local_tools(japan_app):
    from sense27 import tools

    app = japan_app
    app.radio(key="sense27_japan_workflow").set_value("근거 조회").run()
    app.text_input(key="sense27_evidence_query").set_value("METI").run()
    cards = tools.search_evidence("METI", limit=6)["cards"]
    assert cards and not app.exception
    assert all(any(card["id"] in panel.label for panel in app.expander) for card in cards)
    app.text_input(key="sense27_evidence_query").set_value("match-no-such-agency").run()
    assert any("검색 결과가 없습니다" in info.value for info in app.info)
    app.radio(key="sense27_japan_workflow").set_value("시나리오 비교").run()
    next(b for b in app.button if b.label == "시나리오별 전망 계산").click().run()
    assert not app.exception and len(app.chat_message) == 2
    assert all(s["label"] in app.chat_message[-1].markdown[0].value for s in tools.list_scenarios()["scenarios"])
    assert len(app.get("download_button")) == 1
    next(b for b in app.button if b.label == "분석 홈으로").click().run()
    assert app.radio(key="sense27_japan_workflow") and not app.chat_message


def test_japan_history_stays_private_and_resumes_on_return(japan_app):
    app = japan_app
    question = "발주시차가 두 달이면 지금 일본향 ABS 공급 준비를 앞당겨야 하나요?"
    app.chat_input[0].set_value(question).run()
    assert not app.exception
    before = app.chat_message[-1].markdown[0].value
    assert "**앞당김**" in before
    app.selectbox(key="sense27_product").set_value("냉장고").run()
    assert_workspace_hidden(app)
    assert any("준비 중" in message.value for message in app.info)
    app.selectbox(key="sense27_product").set_value("가정용 에어컨").run()
    assert app.chat_message[-1].markdown[0].value == before
    app.selectbox(key="sense27_market").set_value("미국").run()
    assert app.selectbox(key="sense27_product").value is None
    assert_workspace_hidden(app)
    app.selectbox(key="sense27_product").set_value("가정용 에어컨").run()
    assert_workspace_hidden(app)
    app.selectbox(key="sense27_market").set_value("일본").run()
    assert app.selectbox(key="sense27_product").value is None
    assert_workspace_hidden(app)
    app.selectbox(key="sense27_product").set_value("가정용 에어컨").run()
    assert not app.exception and app.chat_message[-1].markdown[0].value == before
    app.chat_input[0].set_value("판정 폭을 15%로 바꾸면 지금 발주는?").run()
    assert not app.exception and "**유지**" in app.chat_message[-1].markdown[0].value

    next(w for w in app.sidebar.selectbox if w.label == "응답 방식").set_value("Claude").run()
    next(w for w in app.sidebar.text_input if w.label == "모델명").set_value("demo-model").run()
    app.selectbox(key="sense27_market").set_value("독일").run()
    app.selectbox(key="sense27_market").set_value("일본").run()
    assert_workspace_hidden(app)
    app.selectbox(key="sense27_product").set_value("가정용 에어컨").run()
    assert not app.exception and not app.chat_message
    assert next(w for w in app.sidebar.selectbox if w.label == "응답 방식").value == "Claude"
    assert next(w for w in app.sidebar.text_input if w.label == "모델명").value == "demo-model"
    next(w for w in app.sidebar.selectbox if w.label == "응답 방식").set_value("오프라인").run()
    assert not app.exception and "**유지**" in app.chat_message[-1].markdown[0].value


def test_japan_workflows_and_download_follow_selected_turn_and_market(japan_app, monkeypatch):
    import inspect
    from io import BytesIO

    from pypdf import PdfReader
    import streamlit as st

    app = japan_app
    workflow = app.radio(key="sense27_japan_workflow")
    assert workflow.options == ["시장 개요", "시나리오 비교", "공급 준비", "근거 조회"]
    workflow.set_value("공급 준비").run()
    assert app.selectbox(key="sense27_lead_months").value is None
    downloads = []
    download = st.download_button

    def capture(*args, **kwargs):
        downloads.append(inspect.signature(download).bind(*args, **kwargs).arguments)
        return download(*args, **kwargs)

    monkeypatch.setattr(st, "download_button", capture)
    assert next(b for b in app.button if b.label == "공급 준비 시점 판단").disabled
    app.selectbox(key="sense27_lead_months").set_value(2).run()
    next(b for b in app.button if b.label == "공급 준비 시점 판단").click().run()
    assert not app.exception and "**앞당김**" in app.chat_message[-1].markdown[0].value
    app.chat_input[0].set_value("판정 폭을 15%로 바꾸면 지금 발주는?").run()
    assert not app.exception and not app.error
    assert downloads and len(app.get("download_button")) == 1
    current = downloads[-1]
    assert current["label"] == "구매 검토 보고서 PDF 다운로드"
    assert current["mime"] == "application/pdf" and current["file_name"].endswith(".pdf")
    pages = PdfReader(BytesIO(current["data"])).pages
    text = "".join("".join(page.extract_text().split()) for page in pages)
    assert "판정폭을15%로바꾸면지금발주는?" in text and "발주판정은유지" in text
    next(w for w in app.sidebar.selectbox if w.label == "대화 기록").set_value(0).run()
    assert not app.exception
    original = downloads[-1]["data"]
    text = "".join("".join(page.extract_text().split()) for page in PdfReader(BytesIO(original)).pages)
    assert "발주판정은앞당김" in text and "판정폭을15%" not in text
    downloads.clear()
    app.selectbox(key="sense27_market").set_value("미국").run()
    assert_workspace_hidden(app)
    assert not downloads
    app.selectbox(key="sense27_market").set_value("일본").run()
    assert_workspace_hidden(app)
    assert not downloads
    app.selectbox(key="sense27_product").set_value("가정용 에어컨").run()
    assert not app.exception and app.get("download_button") and downloads[-1]["data"] == original


def test_supply_preparation_previews_only_inherited_common_conditions(japan_app):
    app = japan_app

    def open_supply():
        next(b for b in app.button if b.label == "분석 홈으로").click().run()
        app.radio(key="sense27_japan_workflow").set_value("공급 준비").run()
        assert not app.exception
        return [c.value for c in app.caption if "이어지는 조건" in c.value]

    app.chat_input[0].set_value("발주시차 두 달, 판정 폭 15%면 지금 발주는?").run()
    app.chat_input[0].set_value("빠른 반동 시나리오의 늘어나는 물량 중 일본 내 생산 몫을 0.269로 바꾸면?").run()
    caption, = open_supply()
    assert "판정 폭 15%" in caption and "0.269" not in caption

    app.chat_input[0].set_value("늘어나는 물량 중 일본 내 생산 몫을 0.269로 바꾸면 지금 발주는?").run()
    caption, = open_supply()
    assert all(s in caption for s in ("판정 폭 15%", "일본 내 생산이 맡는 몫 0.269", "새 대화"))
    assert next(b for b in app.button if b.label == "공급 준비 시점 판단").disabled
    next(b for b in app.sidebar.button if b.label == "새 대화").click().run()
    app.radio(key="sense27_japan_workflow").set_value("공급 준비").run()
    assert not app.exception and not any("이어지는 조건" in c.value for c in app.caption)

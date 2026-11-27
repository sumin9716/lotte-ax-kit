from pathlib import Path

import pytest


@pytest.fixture
def world_app(monkeypatch):
    # 화면 테스트는 선택 의존성(.[app])이 있을 때만 돈다. 없으면 픽스처 오류 대신 건너뛴다.
    AppTest = pytest.importorskip("streamlit.testing.v1").AppTest

    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    path = Path(__file__).resolve().parents[1] / "ui" / "app.py"
    app = AppTest.from_file(str(path), default_timeout=10).run()
    assert not app.exception and not app.error
    return app


@pytest.fixture
def japan_app(world_app):
    world_app.selectbox(key="sense27_market").set_value("일본").run()
    world_app.selectbox(key="sense27_product").set_value("가정용 에어컨").run()
    assert not world_app.exception and not world_app.error
    return world_app

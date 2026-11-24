from pathlib import Path

import pytest


@pytest.fixture
def world_app(monkeypatch):
    from streamlit.testing.v1 import AppTest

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

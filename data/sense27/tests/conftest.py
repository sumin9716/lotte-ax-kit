import os
from pathlib import Path

import pytest

from sense27 import claude_config


@pytest.fixture(autouse=True)
def isolated_claude_config(tmp_path, monkeypatch):
    monkeypatch.setattr(claude_config, "PROJECT", tmp_path)
    for key in tuple(os.environ):
        if key.startswith(("ANTHROPIC_", "SENSE27_CLAUDE_")):
            monkeypatch.delenv(key)


@pytest.fixture
def single_round_claude(monkeypatch):
    monkeypatch.setenv("SENSE27_CLAUDE_SINGLE_ROUND", "1")


@pytest.fixture
def world_app(monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    path = Path(__file__).resolve().parents[1] / "ui" / "app.py"
    app = AppTest.from_file(str(path), default_timeout=30).run()
    assert not app.exception and not app.error
    return app


@pytest.fixture
def japan_app(world_app):
    world_app.selectbox(key="sense27_market").set_value("일본").run()
    world_app.selectbox(key="sense27_product").set_value("가정용 에어컨").run()
    assert not world_app.exception and not world_app.error
    return world_app

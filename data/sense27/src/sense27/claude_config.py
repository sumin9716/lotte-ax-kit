"""본선 앱과 평가기가 사용하는 Claude API 설정."""
import os
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
DEFAULT_MODEL = "claude-opus-5-5"


def claude_settings():
    """환경 변수를 먼저 쓰고, 저장소 또는 실행 ZIP 안의 .env에서 빠진 값을 찾는다."""
    settings = {}
    path = PROJECT / ".env"
    if not path.is_file() and PROJECT.name == "sense27" and PROJECT.parent.name == "data":
        path = PROJECT.parents[1] / ".env"
    if path.is_file():
        from dotenv import dotenv_values

        settings = dotenv_values(path, interpolate=False, encoding="utf-8-sig")
    key = os.environ.get("ANTHROPIC_API_KEY", settings.get("ANTHROPIC_API_KEY")) or ""
    model = os.environ.get("ANTHROPIC_MODEL", settings.get("ANTHROPIC_MODEL")) or ""
    return key.strip(), model.strip() or DEFAULT_MODEL

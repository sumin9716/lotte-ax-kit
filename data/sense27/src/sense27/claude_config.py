"""본선 앱과 평가기가 사용하는 Claude API 설정."""
import math
import os
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
DEFAULT_MODEL = "claude-opus-5-5"
DEFAULT_TIMEOUT_SECONDS = 30.0


def claude_timeout_seconds():
    """한 질문의 전체 Claude 대기 시간. 환경 변수로 45초 이내에서 조정한다."""
    try:
        seconds = float(os.environ.get("SENSE27_CLAUDE_TIMEOUT_SECONDS", DEFAULT_TIMEOUT_SECONDS))
    except ValueError:
        return DEFAULT_TIMEOUT_SECONDS
    return min(seconds, 45.0) if math.isfinite(seconds) and seconds > 0 else DEFAULT_TIMEOUT_SECONDS


def environment_settings(defaults=None):
    """평가와 프로그램 호출은 프로세스에 지정된 설정만 사용한다."""
    defaults = defaults or {}
    key = os.environ.get("ANTHROPIC_API_KEY", defaults.get("ANTHROPIC_API_KEY")) or ""
    model = os.environ.get("ANTHROPIC_MODEL", defaults.get("ANTHROPIC_MODEL")) or ""
    return key.strip(), model.strip() or DEFAULT_MODEL


def claude_settings():
    """배포 화면은 저장소 또는 실행 ZIP의 .env를 환경 변수의 기본값으로 쓴다."""
    settings = {}
    path = PROJECT / ".env"
    if not path.is_file() and PROJECT.name == "sense27" and PROJECT.parent.name == "data":
        path = PROJECT.parents[1] / ".env"
    if path.is_file():
        from dotenv import dotenv_values

        settings = dotenv_values(path, interpolate=False, encoding="utf-8-sig")
    return environment_settings(settings)

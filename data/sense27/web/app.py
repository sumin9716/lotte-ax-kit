"""로컬 시연용 단일 프로세스 서버. 실행은 저장소 루트에서 make sense-web."""
from __future__ import annotations

import logging
import secrets
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock
from urllib.parse import quote

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.trustedhost import TrustedHostMiddleware

from sense27.agent_app import Conversation
from sense27.claude_config import claude_settings
from sense27.judgment_comparison import completed_judgment
from sense27.markets import MARKET_CODES, PRODUCT_CODES
from sense27.report_data import build_report
from sense27.report_pdf import build_report_pdf
from .views import snapshot_context, turn_context


HERE = Path(__file__).resolve().parent
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
templates = Jinja2Templates(directory=HERE / "templates")
COOKIE = "sense27_web_session"
IDLE_SECONDS = 4 * 60 * 60
logger = logging.getLogger(__name__)


@dataclass
class Chat:
    agent: Conversation
    turns: list = field(default_factory=list)
    selected: int | None = None


@dataclass
class Workspace:
    market: str = ""
    product: str = ""
    mode: str = ""
    chats: dict = field(default_factory=dict)
    next_turn_id: int = 0
    request_token: str = field(default_factory=secrets.token_urlsafe)
    last_used: float = field(default_factory=time.monotonic)
    lock: Lock = field(default_factory=Lock)

    @property
    def active(self):
        return (MARKET_CODES.get(self.market), PRODUCT_CODES.get(self.product)) == ("JP", "residential_ac")

    @property
    def scope(self):
        return self.market, self.product, self.mode

    def rotate_token(self):
        self.request_token = secrets.token_urlsafe()


sessions = OrderedDict()
sessions_lock = Lock()

BASE_QUESTION = ("발주시차 2개월이면 공급을 앞당길까요?", "발주시차가 두 달이면 지금 일본향 ABS 공급 준비를 앞당겨야 하나요?")
BAND_QUESTION = ("판정 폭을 15%로 바꾸면?", "판정 폭을 15%로 바꾸면 지금 발주는?")
EVIDENCE_QUESTION = ("반대 근거를 확인할까요?", "반대 근거를 보여 주세요.")
SCENARIO_QUESTION = ("생산 시나리오를 비교할까요?", "2027년 일본 내 에어컨 생산은 어떻게 될까요? 시나리오별로 보여 주세요.")


def quick_questions(turns):
    """다음 질문은 열람 중인 기록이 아니라 실제로 이어지는 대화 조건에서 고른다."""
    for turn in reversed(turns):
        call = completed_judgment(turn)
        if call:
            paths = call["result"]["scenarios"]
            options = [EVIDENCE_QUESTION, SCENARIO_QUESTION]
            if any(path.get("band_pct") != 15 for path in paths):
                options.insert(0, BAND_QUESTION)
            break
    else:
        options = [BASE_QUESTION, SCENARIO_QUESTION, EVIDENCE_QUESTION]
    last_question = turns[-1]["question"] if turns else None
    return [option for option in options if option[1] != last_question]


@app.middleware("http")
async def attach_workspace(request: Request, call_next):
    if request.url.path.startswith("/static/"):
        return await call_next(request)
    origin = request.headers.get("origin")
    if request.method == "POST" and origin and origin != f"{request.url.scheme}://{request.headers.get('host')}":
        return Response(status_code=403)
    session_id = request.cookies.get(COOKIE)
    now = time.monotonic()
    with sessions_lock:
        while sessions and next(iter(sessions.values())).last_used <= now - IDLE_SECONDS:
            sessions.popitem(last=False)
        if session_id not in sessions:
            session_id = secrets.token_urlsafe(32)
            if len(sessions) >= 256:
                sessions.popitem(last=False)
            sessions[session_id] = Workspace()
        state = sessions[session_id]
        state.last_used = now
        sessions.move_to_end(session_id)
    request.state.workspace = state
    response = await call_next(request)
    response.set_cookie(COOKIE, session_id, httponly=True, samesite="strict",
                        secure=request.url.scheme == "https", max_age=IDLE_SECONDS)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Vary"] = "HX-Request, Cookie"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def page(request, state, error=None):
    partial = request.headers.get("HX-Request", "").lower() == "true"
    if request.method == "POST" and not partial and not error:
        return RedirectResponse("/", status_code=303)
    has_key, model = False, ""
    chat = None
    if state.active:
        key, model = claude_settings()
        has_key = bool(key)
        if not state.mode:
            state.mode = "anthropic" if has_key else "offline"
        chat = state.chats.get(state.scope)
    selected = chat.selected if chat else None
    context = {
        "market": state.market, "product": state.product, "active": state.active,
        "markets": list(MARKET_CODES), "products": list(PRODUCT_CODES),
        "mode": state.mode, "has_key": has_key, "model": model, "error": error,
        "history": [turn["question"] for turn in chat.turns] if chat else [],
        "quick_questions": quick_questions(chat.turns if chat else []) if state.active else [],
        "turn_ids": [turn["id"] for turn in chat.turns] if chat else [],
        "selected": selected, "request_token": state.request_token,
        "snapshot": snapshot_context() if state.active and selected is None else None,
        "result": turn_context(chat.turns, selected) if selected is not None else None,
    }
    return templates.TemplateResponse(request=request, name="workspace.html" if partial else "index.html",
                                      context=context)


@app.get("/")
def home(request: Request):
    state = request.state.workspace
    with state.lock:
        return page(request, state)


@app.post("/market")
def choose_market(request: Request, market: str = Form("")):
    state = request.state.workspace
    with state.lock:
        if market and market not in MARKET_CODES:
            return page(request, state, "목록에서 국가·지역을 선택해 주세요.")
        if market != state.market:
            state.market, state.product = market, ""
            state.rotate_token()
        return page(request, state)


@app.post("/product")
def choose_product(request: Request, product: str = Form("")):
    state = request.state.workspace
    with state.lock:
        if not state.market or (product and product not in PRODUCT_CODES):
            return page(request, state, "국가·지역을 고른 뒤 목록에서 품목을 선택해 주세요.")
        if product != state.product:
            state.product = product
            state.rotate_token()
        return page(request, state)


@app.post("/mode")
def choose_mode(request: Request, mode: str = Form("")):
    state = request.state.workspace
    with state.lock:
        if not state.active:
            raise HTTPException(404)
        if mode not in ("anthropic", "offline"):
            return page(request, state, "응답 방식을 선택해 주세요.")
        if mode == "anthropic" and not claude_settings()[0]:
            return page(request, state, "Claude를 사용하려면 서버에 Anthropic API 키를 설정해 주세요.")
        if mode != state.mode:
            state.mode = mode
            state.rotate_token()
        return page(request, state)


@app.post("/ask")
def ask(request: Request, question: str = Form(""), request_token: str = Form("")):
    state = request.state.workspace
    with state.lock:
        if not state.active:
            raise HTTPException(404)
        if request_token != state.request_token:
            return page(request, state, "요청이 이미 처리됐거나 선택이 바뀌었습니다. 현재 대화 기록을 확인해 주세요.")
        question = question.strip()
        if not question or len(question) > 4000:
            return page(request, state, "질문을 1~4,000자로 입력해 주세요.")
        chat = state.chats.get(state.scope)
        if chat is None:
            key, model = claude_settings()
            if not state.mode:
                state.mode = "anthropic" if key else "offline"
            chat = Chat(Conversation(provider=state.mode, model=model if state.mode == "anthropic" else None))
            state.chats[state.scope] = chat
        state.rotate_token()
        try:
            reply = chat.agent.ask(question)
        except Exception:
            logger.exception("SENSE-27 분석 요청 실패")
            return page(request, state, "답변을 완료하지 못했습니다. 다시 시도해 주세요.")
        chat.turns.append({"id": state.next_turn_id, "question": question, "reply": reply})
        state.next_turn_id += 1
        chat.selected = len(chat.turns) - 1
        return page(request, state)


def saved_turn(state, turn_id):
    chat = state.chats.get(state.scope) if state.active else None
    if chat is not None:
        for index, turn in enumerate(chat.turns):
            if turn["id"] == turn_id:
                return chat, index
    raise HTTPException(404)


@app.get("/turn/{turn_id}")
def show_turn(request: Request, turn_id: int):
    state = request.state.workspace
    with state.lock:
        chat, index = saved_turn(state, turn_id)
        chat.selected = index
        return page(request, state)


@app.get("/overview")
def overview(request: Request):
    state = request.state.workspace
    with state.lock:
        chat = state.chats.get(state.scope)
        if chat:
            chat.selected = None
        return page(request, state)


@app.post("/reset")
def reset(request: Request, request_token: str = Form("")):
    state = request.state.workspace
    with state.lock:
        if not state.active:
            raise HTTPException(404)
        if request_token != state.request_token:
            return page(request, state, "대화가 바뀌었습니다. 현재 기록을 확인해 주세요.")
        state.chats.pop(state.scope, None)
        state.rotate_token()
        return page(request, state)


@app.get("/report/{turn_id}.pdf")
def report(request: Request, turn_id: int):
    state = request.state.workspace
    with state.lock:
        chat, index = saved_turn(state, turn_id)
        turn = chat.turns[index]
        if "report_pdf" not in turn:
            reply = turn["reply"]
            model = reply.get("model") if reply.get("provider") == "anthropic" else None
            turn["report_pdf"] = build_report_pdf(build_report(turn["question"], reply, model=model))
        name = quote(f"SENSE-27_JP_구매검토_{index + 1:02d}.pdf")
        return Response(turn["report_pdf"], media_type="application/pdf",
                        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}"})

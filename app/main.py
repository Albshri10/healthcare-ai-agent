"""Single-worker, loopback-only FastAPI entry point for the local agent."""

from mimetypes import add_type
from pathlib import Path
from secrets import token_urlsafe
from threading import Lock
from time import monotonic

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.evidence import TurnTables, build_report
from src.agent.conversation import AgentSession
from src.agent.intent_parser import MODEL


TITLE = "Agentic AI Healthcare Analytics and Decision Support System"
STATIC = Path(__file__).resolve().parent / "static"
# Browsers require a JavaScript MIME type for ES modules. Some Windows
# installations register .js as plain text.
add_type("text/javascript", ".js")
add_type("text/css", ".css")
add_type("font/woff", ".woff")
app = FastAPI(title=TITLE, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
app.mount("/static", StaticFiles(directory=STATIC), name="static")


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)

    question: str = Field(min_length=1, max_length=600)
    context: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{43}$")
    reference: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{43}$")


class Reset(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    context: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")


class PendingChats:
    """Single-use handles for a clarification or metric/year. Never retain answers or tables."""

    def __init__(self, ttl=900, capacity=128):
        self.ttl = ttl
        self.capacity = capacity
        self._lock = Lock()
        self._items: dict[str, tuple[float, AgentSession]] = {}

    def _expire(self, now):
        while self._items:
            first = next(iter(self._items))
            if self._items[first][0] > now:
                break
            del self._items[first]

    def save(self, session: AgentSession) -> str:
        with self._lock:
            now = monotonic()
            self._expire(now)
            if len(self._items) >= self.capacity:
                del self._items[next(iter(self._items))]
            token = token_urlsafe(32)
            self._items[token] = (now + self.ttl, session)
            return token

    def take(self, token: str) -> AgentSession | None:
        with self._lock:
            self._expire(monotonic())
            entry = self._items.pop(token, None)
            return entry[1] if entry else None


pending = PendingChats()


@app.middleware("http")
async def local_requests(request: Request, call_next):
    if request.method == "POST":
        origin = request.headers.get("origin")
        if origin and origin != f"{request.url.scheme}://{request.headers.get('host', '')}":
            return JSONResponse({"error": "origin"}, status_code=403)
        content_type = request.headers.get("content-type", "").split(";")[0]
        if content_type.strip().lower() != "application/json":
            return JSONResponse({"error": "json_required"}, status_code=415)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; object-src 'none'; base-uri 'none'; "
        "form-action 'none'; frame-ancestors 'none'"
    )
    return response


@app.exception_handler(RequestValidationError)
async def invalid_input(request: Request, exc: RequestValidationError):
    # Do not echo questions, context handles or other input in error responses.
    return JSONResponse({"error": "invalid_input"}, status_code=422)


@app.get("/")
def home():
    return FileResponse(STATIC / "index.html", media_type="text/html")


@app.post("/api/reset")
def reset(body: Reset):
    session = pending.take(body.context)
    if session is not None:
        session.reset()
    return {"ok": True}


@app.post("/api/chat")
def chat(body: Message):
    # FastAPI runs this synchronous path in a worker thread. No lock is held
    # during a model request, database access or forecasting.
    if body.context and body.reference:
        return JSONResponse({"error": "invalid_input"}, status_code=422)
    if body.context:
        session = pending.take(body.context)
        if session is None or session._pending is None:
            return JSONResponse({"error": "expired_context"}, status_code=409)
    else:
        # A missing observation reference must not block a new independent
        # question or authorize a confirmation. Fall back to a fresh session.
        session = pending.take(body.reference) if body.reference else None
        if session is None or session.observed is None:
            session = AgentSession()

    tables = TurnTables()
    try:
        answer = session.ask(body.question, primary_kpis=tables)
        result = answer.turn.result
        report = build_report(result, tables)
        # Only the agent knows if "yes" can safely confirm a specific scope.
        # Missing target alone can also mean unsupported or ambiguous scope.
        waiting = session._pending
        follow_up = None
        if waiting:
            follow_up = {
                "confirm": waiting.proposed is not None,
                "year": waiting.fields.year,
            }
        error = None
        if result.status == "error":
            if tables.load_failed:
                error = "data_source"
            elif result.reason == "Local model unavailable.":
                error = "local_model"
            else:
                error = "agent"
        # Hypothetical counts have no date of their own and never enter the time series.
        extra = {}
        case = result.scenario
        if result.status == "scenario" and case and case.baseline == result.actual:
            extra["scenario"] = {
                "target": case.baseline.request.target,
                "year": case.baseline.request.year,
                "actual": case.baseline.value,
                "basis_points": case.basis_points,
                "value": case.value,
                "difference": case.difference,
                "percent": case.percent,
            }
        return JSONResponse({
            **extra,
            "language": answer.language,
            "text": answer.text,
            "status": result.status,
            "topic": result.topic,
            "error": error,
            "model": MODEL if answer.generated or answer.turn.parsed is not None else None,
            "generated": answer.generated,
            "context": pending.save(session) if waiting else None,
            "reference": pending.save(session) if session.observed and not waiting else None,
            "follow_up": follow_up,
            "report": report,
        }, status_code=503 if error else 200)
    except Exception:
        # An unexpected integration failure must not return a sample answer,
        # model output, traceback or connection information.
        return JSONResponse({"error": "internal"}, status_code=500)

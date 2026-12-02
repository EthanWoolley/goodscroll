from dotenv import load_dotenv

load_dotenv()

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from starlette.exceptions import HTTPException

from backend.config import get_settings
from backend.db.session import engine
from backend.routes.auth import router as auth_router
from backend.routes.events import router as events_router
from backend.routes.feed import router as feed_router
from backend.routes.legal import router as legal_router
from backend.routes.projects import router as projects_router
from backend.routes.rss import router as rss_router
from backend.routes.saved import router as saved_router
from backend.routes.users import router as users_router
from backend.routes.wikipedia import router as wikipedia_router
from backend.services import http, pipeline
from backend.services.llm import LLMError

settings = get_settings()

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("goodscroll")

if settings.sentry_dsn:
    import sentry_sdk

    def _scrub(event, _hint):
        # Never send headers: they carry session tokens and Anthropic keys.
        request = event.get("request") or {}
        request.pop("headers", None)
        request.pop("cookies", None)
        request.pop("data", None)
        return event

    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        environment=settings.environment,
        send_default_pii=False,
        traces_sample_rate=0.1,
        before_send=_scrub,
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Schema changes come from Alembic (`alembic upgrade head`), which the
    # Docker entrypoint runs before starting the server.
    try:
        await pipeline.recover_interrupted()
    except Exception:  # a missing table on a fresh database shouldn't stop startup
        log.exception("Couldn't check for interrupted jobs")
    yield
    await http.close_client()
    await engine.dispose()


app = FastAPI(title="GoodScroll API", version="0.1.0", lifespan=lifespan)

# Auth is a bearer token, not a cookie, so credentials mode isn't needed and a
# wildcard origin is safe. Set CORS_ORIGINS to narrow it anyway.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    # The last four are sent by the app's server-sent events client.
    allow_headers=[
        "Authorization",
        "Content-Type",
        "X-Anthropic-Key",
        "Cache-Control",
        "X-Requested-With",
        "Last-Event-ID",
    ],
)


@app.middleware("http")
async def access_log(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    if request.url.path != "/health":
        log.info(
            "%s %s %s %.0fms",
            request.method,
            request.url.path,
            response.status_code,
            (time.perf_counter() - start) * 1000,
        )
    return response


def _error(status: int, code: str, message: str, headers: dict | None = None) -> JSONResponse:
    return JSONResponse(
        status_code=status, content={"code": code, "message": message}, headers=headers
    )


@app.exception_handler(LLMError)
async def llm_error(_request: Request, exc: LLMError):
    return _error(exc.status_code, exc.code, exc.message)


@app.exception_handler(HTTPException)
async def http_error(_request: Request, exc: HTTPException):
    """Every error body is {"code", "message"} so the app can show `message` as is."""
    if isinstance(exc.detail, dict) and "message" in exc.detail:
        return _error(exc.status_code, exc.detail.get("code", "error"), exc.detail["message"],
                      exc.headers)
    code = {404: "not_found", 405: "not_allowed"}.get(exc.status_code, "error")
    message = exc.detail if isinstance(exc.detail, str) else "Request failed."
    return _error(exc.status_code, code, message, exc.headers)


@app.exception_handler(RequestValidationError)
async def validation_error(_request: Request, exc: RequestValidationError):
    first = exc.errors()[0] if exc.errors() else {}
    field = ".".join(str(p) for p in first.get("loc", [])[1:]) or "request"
    return _error(422, "invalid", f"Check {field}: {first.get('msg', 'invalid value')}.")


@app.exception_handler(Exception)
async def unexpected_error(_request: Request, exc: Exception):
    log.exception("Unhandled error", exc_info=exc)
    return _error(500, "server_error", "Something went wrong on our side. Try again.")


@app.get("/health", include_in_schema=False)
async def health():
    async with engine.connect() as conn:
        await conn.execute(text("SELECT 1"))
    return {"ok": True}


app.include_router(auth_router)
app.include_router(feed_router)
app.include_router(projects_router)
app.include_router(users_router)
app.include_router(rss_router)
app.include_router(wikipedia_router)
app.include_router(saved_router)
app.include_router(events_router)
app.include_router(legal_router)

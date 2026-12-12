"""HTTP API for the current Bank of Canada policy rate and its changes."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import Response as RawResponse

from app.boc import BocClient, RateUnavailable, summarize
from app.cache import RateCache, bind_cache_metrics
from app.config import Settings
from app.metrics import MetricsMiddleware, metrics_payload
from app.schemas import HistoryResponse, RateResponse, history_response, rate_response

log = logging.getLogger("rateboard")

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)


def _retry_delay(cache: RateCache) -> int:
    if cache.populated:
        return cache.ttl_seconds
    return min(60, cache.ttl_seconds)


async def _refresh_loop(cache: RateCache) -> None:
    while True:
        try:
            await asyncio.sleep(_retry_delay(cache))
            await cache.refresh()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("scheduled refresh failed")


def create_app(cache: RateCache | None = None, settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    if cache is None:
        cache = RateCache(BocClient(settings), ttl_seconds=settings.cache_ttl_seconds)
    bind_cache_metrics(cache)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            await app.state.cache.refresh()
        except Exception:
            log.exception("initial Bank of Canada refresh failed")
        task = asyncio.create_task(_refresh_loop(app.state.cache))
        try:
            yield
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    app = FastAPI(
        title="Rateboard",
        version="0.1.0",
        summary="Bank of Canada policy interest rate.",
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
    )
    app.state.cache = cache
    app.state.settings = settings
    app.add_middleware(MetricsMiddleware)

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    def readyz(request: Request) -> dict[str, str]:
        if not request.app.state.cache.populated:
            raise HTTPException(status_code=503, detail="rate data is not ready")
        return {"status": "ready"}

    @app.get("/api/v1/rate", response_model=RateResponse)
    async def current_rate(request: Request, response: Response) -> RateResponse:
        snapshot = await _load(request)
        _cache_headers(response, snapshot.stale)
        summary = summarize(snapshot.series)
        return rate_response(snapshot, request.app.state.settings, summary)

    @app.get("/api/v1/history", response_model=HistoryResponse)
    async def history(request: Request, response: Response) -> HistoryResponse:
        snapshot = await _load(request)
        _cache_headers(response, snapshot.stale)
        return history_response(snapshot, summarize(snapshot.series))

    @app.get("/metrics")
    def scrape() -> RawResponse:
        payload, content_type = metrics_payload()
        return RawResponse(content=payload, media_type=content_type)

    return app


async def _load(request: Request):
    try:
        return await request.app.state.cache.get()
    except RateUnavailable as exc:
        raise HTTPException(
            status_code=503,
            detail="Bank of Canada rate data is unavailable",
        ) from exc


def _cache_headers(response: Response, stale: bool) -> None:
    response.headers["Cache-Control"] = "public, max-age=300"
    if stale:
        response.headers["X-Rateboard-Stale"] = "true"


app = create_app()

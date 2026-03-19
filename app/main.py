from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.admin import router as admin_router
from app.api.webhook import install_limiters, router as webhook_router
from app.config import get_settings
from app.database import Base, engine
from app.security.middleware import install_security_middleware
from app.security.rate_limit import SlidingWindowLimiter
from app.services.scheduler import SchedulerService

settings = get_settings()
logging.basicConfig(level=settings.log_level)
scheduler = SchedulerService()


@asynccontextmanager
async def full_lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    scheduler.start()
    yield
    scheduler.shutdown()


@asynccontextmanager
async def light_lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield


def create_app(include_admin: bool = True, include_webhook: bool = True, enable_scheduler: bool = True) -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        docs_url=None,
        redoc_url=None,
        lifespan=full_lifespan if enable_scheduler else light_lifespan,
    )
    install_security_middleware(app)
    install_limiters(
        SlidingWindowLimiter(settings.ip_rate_limit_per_minute),
        SlidingWindowLimiter(settings.chat_rate_limit_per_minute),
    )
    if include_webhook:
        app.include_router(webhook_router)
    if include_admin:
        app.include_router(admin_router)

    @app.get("/healthz")
    def healthz():
        return {"ok": True}

    @app.exception_handler(404)
    async def not_found_handler(_: Request, __):
        return JSONResponse(status_code=404, content={"detail": "not found"})

    return app


app = create_app(include_admin=True, include_webhook=True, enable_scheduler=True)
public_app = create_app(include_admin=False, include_webhook=True, enable_scheduler=True)
admin_app = create_app(include_admin=True, include_webhook=False, enable_scheduler=False)

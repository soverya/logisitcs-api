from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.accounts.router import me_router
from app.accounts.router import router as accounts_router
from app.bookings.router import router as bookings_router
from app.core import health
from app.core.errors import install_error_handlers
from app.core.session import create_engine_and_sessions
from app.core.settings import Settings, load_settings
from app.listings.router import router as listings_router
from app.offers.router import router as offers_router

API_PREFIX = "/api/v1"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    yield
    await app.state.engine.dispose()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    app = FastAPI(title="Logistics API", lifespan=lifespan)
    app.state.settings = settings
    app.state.engine, app.state.session_factory = create_engine_and_sessions(settings.database_url)
    install_error_handlers(app)
    app.include_router(health.router)
    app.include_router(accounts_router, prefix=API_PREFIX)
    app.include_router(me_router, prefix=API_PREFIX)
    app.include_router(listings_router, prefix=API_PREFIX)
    app.include_router(offers_router, prefix=API_PREFIX)
    app.include_router(bookings_router, prefix=API_PREFIX)
    return app

from fastapi import FastAPI

from app.core import health
from app.core.settings import Settings, load_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    app = FastAPI(title="Logistics API")
    app.state.settings = settings or load_settings()
    app.include_router(health.router)
    return app

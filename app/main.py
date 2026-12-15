from fastapi import FastAPI

from app.core import health


def create_app() -> FastAPI:
    app = FastAPI(title="Logistics API")
    app.include_router(health.router)
    return app


app = create_app()

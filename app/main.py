from fastapi import FastAPI

from app.api.routes.health import router as health_router
from app.core.config import get_settings

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description=(
        "Shared product catalogue search and image intelligence service for RivoCity."
    ),
)

app.include_router(health_router)

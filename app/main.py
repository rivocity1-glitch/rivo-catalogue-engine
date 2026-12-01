from fastapi import FastAPI

from app.api.routes.admin_ui import router as admin_ui_router
from app.api.routes.admin_ui import router as admin_ui_router
from app.api.routes.admin_ui import router as admin_ui_router
from app.api.routes.catalogue import router as catalogue_router
from app.api.routes.health import router as health_router
from app.api.routes.images import router as images_router
from app.api.routes.imports import router as imports_router
from app.api.routes.normalization import router as normalization_router
from app.core.config import get_settings

settings = get_settings()
if settings.app_env.lower() == "production" and not (settings.admin_api_key or settings.api_key):
    raise RuntimeError("RIVO_ENGINE_ADMIN_KEY (or RIVO_ENGINE_API_KEY) must be configured in production.")

app = FastAPI(
    title=settings.app_name,
    version="0.2.0",
    description="Shared product catalogue search and image intelligence service for RivoCity.",
)

app.include_router(health_router)
app.include_router(admin_ui_router)
app.include_router(admin_ui_router)
app.include_router(admin_ui_router)
app.include_router(normalization_router)
app.include_router(catalogue_router)
app.include_router(images_router)
app.include_router(imports_router)

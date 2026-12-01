import secrets

from fastapi import Header, HTTPException

from app.core.config import get_settings


async def require_api_key(x_rivo_engine_key: str | None = Header(default=None)) -> None:
    settings = get_settings()
    if settings.app_env.lower() != "production" and not settings.api_key:
        return
    if not settings.api_key:
        raise HTTPException(status_code=503, detail="Service API key is not configured.")
    if not x_rivo_engine_key or not secrets.compare_digest(x_rivo_engine_key, settings.api_key):
        raise HTTPException(status_code=401, detail="Invalid or missing service API key.")

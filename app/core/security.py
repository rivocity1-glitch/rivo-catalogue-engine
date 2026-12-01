import secrets
from collections.abc import Iterable

from fastapi import Header, HTTPException

from app.core.config import get_settings


def _authorize(provided_key: str | None, allowed_keys: Iterable[str | None]) -> None:
    settings = get_settings()
    configured = [key for key in allowed_keys if key]
    any_configured = any([
        settings.api_key,
        settings.admin_api_key,
        settings.vendor_api_key,
        settings.customer_api_key,
    ])
    if not any_configured and settings.app_env.lower() != "production":
        return
    if not configured:
        raise HTTPException(status_code=503, detail="Required role-specific service API key is not configured.")
    if not provided_key or not any(secrets.compare_digest(provided_key, key) for key in configured):
        raise HTTPException(status_code=401, detail="Invalid or missing service API key.")


async def require_api_key(x_rivo_engine_key: str | None = Header(default=None)) -> None:
    settings = get_settings()
    _authorize(
        x_rivo_engine_key,
        [
            settings.api_key,
            settings.admin_api_key,
            settings.vendor_api_key,
            settings.customer_api_key,
        ],
    )


async def require_admin_api_key(x_rivo_engine_key: str | None = Header(default=None)) -> None:
    settings = get_settings()
    _authorize(x_rivo_engine_key, [settings.admin_api_key, settings.api_key])


async def require_vendor_api_key(x_rivo_engine_key: str | None = Header(default=None)) -> None:
    settings = get_settings()
    _authorize(x_rivo_engine_key, [settings.vendor_api_key, settings.admin_api_key, settings.api_key])


async def require_customer_api_key(x_rivo_engine_key: str | None = Header(default=None)) -> None:
    settings = get_settings()
    _authorize(x_rivo_engine_key, [settings.customer_api_key, settings.admin_api_key, settings.api_key])

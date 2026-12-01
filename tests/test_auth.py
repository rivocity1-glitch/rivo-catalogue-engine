import asyncio

import pytest
from fastapi import HTTPException

from app.core.config import get_settings
from app.core.security import (
    require_admin_api_key,
    require_customer_api_key,
    require_vendor_api_key,
)


def test_admin_key_is_required_for_admin_routes(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("RIVO_ENGINE_ADMIN_KEY", "admin-secret")
    monkeypatch.setenv("RIVO_ENGINE_VENDOR_KEY", "vendor-secret")
    monkeypatch.setenv("RIVO_ENGINE_CUSTOMER_KEY", "customer-secret")
    get_settings.cache_clear()
    try:
        asyncio.run(require_admin_api_key("admin-secret"))
        with pytest.raises(HTTPException) as exc:
            asyncio.run(require_admin_api_key("customer-secret"))
        assert exc.value.status_code == 401
    finally:
        get_settings.cache_clear()


def test_vendor_key_cannot_access_customer_only_routes(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("RIVO_ENGINE_VENDOR_KEY", "vendor-secret")
    monkeypatch.setenv("RIVO_ENGINE_CUSTOMER_KEY", "customer-secret")
    get_settings.cache_clear()
    try:
        asyncio.run(require_vendor_api_key("vendor-secret"))
        with pytest.raises(HTTPException) as exc:
            asyncio.run(require_customer_api_key("vendor-secret"))
        assert exc.value.status_code == 401
    finally:
        get_settings.cache_clear()

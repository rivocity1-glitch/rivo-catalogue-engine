import asyncio

import pytest
from fastapi import HTTPException

from app.core.config import get_settings
from app.core.security import (
    require_admin_api_key,
    require_customer_api_key,
    require_vendor_api_key,
)


def test_vendor_key_cannot_access_admin_image_workflow(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("RIVO_ENGINE_VENDOR_KEY", "vendor-secret")
    monkeypatch.delenv("RIVO_ENGINE_ADMIN_KEY", raising=False)
    monkeypatch.delenv("RIVO_ENGINE_API_KEY", raising=False)
    get_settings.cache_clear()
    try:
        with pytest.raises(HTTPException) as error:
            asyncio.run(require_admin_api_key("vendor-secret"))
        assert error.value.status_code == 503

        asyncio.run(require_vendor_api_key("vendor-secret"))
    finally:
        get_settings.cache_clear()


def test_customer_key_cannot_use_vendor_matching_api(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("RIVO_ENGINE_CUSTOMER_KEY", "customer-secret")
    monkeypatch.delenv("RIVO_ENGINE_VENDOR_KEY", raising=False)
    monkeypatch.delenv("RIVO_ENGINE_ADMIN_KEY", raising=False)
    monkeypatch.delenv("RIVO_ENGINE_API_KEY", raising=False)
    get_settings.cache_clear()
    try:
        with pytest.raises(HTTPException) as error:
            asyncio.run(require_vendor_api_key("customer-secret"))
        assert error.value.status_code == 503

        asyncio.run(require_customer_api_key("customer-secret"))
    finally:
        get_settings.cache_clear()

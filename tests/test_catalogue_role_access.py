from fastapi.testclient import TestClient

import app.api.routes.catalogue as catalogue_routes
from app.core.config import get_settings
from app.main import app

client = TestClient(app)


def test_customer_search_uses_customer_key_without_shared_key(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("RIVO_ENGINE_CUSTOMER_KEY", "customer-secret")
    monkeypatch.setenv("RIVO_ENGINE_VENDOR_KEY", "vendor-secret")
    get_settings.cache_clear()

    async def fake_load_catalogue():
        return ([{"id": "master-1", "name": "Tata Salt 1 kg", "brand": "Tata"}], {})

    monkeypatch.setattr(catalogue_routes, "_load_catalogue", fake_load_catalogue)
    try:
        allowed = client.post(
            "/api/v1/search",
            json={"query": "Tata Salt 1 kg", "limit": 5},
            headers={"X-Rivo-Engine-Key": "customer-secret"},
        )
        denied = client.post(
            "/api/v1/search",
            json={"query": "Tata Salt 1 kg", "limit": 5},
            headers={"X-Rivo-Engine-Key": "vendor-secret"},
        )
        assert allowed.status_code == 200
        assert allowed.json()["results"][0]["product_id"] == "master-1"
        assert denied.status_code == 401
    finally:
        get_settings.cache_clear()

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_normalize_endpoint_returns_canonical_pack_size():
    response = client.post("/api/v1/normalize", json={"name": "Rice 1 kg"})
    assert response.status_code == 200
    assert response.json()["pack_value"] == 1000
    assert response.json()["pack_unit"] == "g"


def test_health_endpoint_is_public():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"

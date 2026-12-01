from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_admin_console_is_available():
    response = client.get("/admin")
    assert response.status_code == 200
    assert "Master image review" in response.text
    assert "X-Rivo-Engine-Key" in response.text

import io
import zipfile

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.services.candidate_store import CandidateStore

client = TestClient(app)


def test_export_contains_only_approved_candidates_and_manifest(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCAL_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("RIVO_ENGINE_ADMIN_KEY", "admin-secret")
    monkeypatch.setenv("APP_ENV", "production")
    get_settings.cache_clear()
    try:
        store = CandidateStore()
        candidate_id = "candidate-123"
        filename = f"{candidate_id}.webp"
        (store.images / filename).write_bytes(b"processed-webp-placeholder")
        store.add({
            "id": candidate_id,
            "original_filename": "salt-front.png",
            "stored_filename": filename,
            "sha256": "abc123",
            "perceptual_hash": "ffff0000ffff0000",
            "width": 1000,
            "height": 1000,
            "source": "manufacturer catalogue",
            "source_url": "https://images.example.com/salt-front.png",
            "rights_status": "licensed",
            "rights_note": "License ref LIC-2026-01",
            "suggested_product_id": "master-product-1",
        })
        store.update_status(
            candidate_id,
            "approved_for_export",
            rights_status="licensed",
            rights_note="License ref LIC-2026-01",
            suggested_product_id="master-product-1",
        )

        response = client.get(
            "/api/v1/images/export",
            headers={"X-Rivo-Engine-Key": "admin-secret"},
        )
        assert response.status_code == 200
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            assert "manifest.csv" in archive.namelist()
            assert f"images/master-product-1/{candidate_id}.webp" in archive.namelist()
            manifest = archive.read("manifest.csv").decode("utf-8-sig")
            assert "master-product-1" in manifest
            assert "LIC-2026-01" in manifest
    finally:
        get_settings.cache_clear()

from fastapi.testclient import TestClient

import app.api.routes.images as image_routes
from app.core.config import get_settings
from app.main import app
from app.services.candidate_store import CandidateStore

client = TestClient(app)


def test_mark_published_requires_approved_candidate_and_records_state(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCAL_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("RIVO_ENGINE_ADMIN_KEY", "admin-secret")
    get_settings.cache_clear()

    class FakeCatalogue:
        async def fetch_product_by_id(self, product_id):
            return {"id": product_id, "name": "Tata Salt 1 kg"}

    monkeypatch.setattr(image_routes, "SupabaseCatalogue", FakeCatalogue)
    try:
        store = CandidateStore()
        candidate_id = "candidate-publish-1"
        filename = f"{candidate_id}.webp"
        (store.images / filename).write_bytes(b"webp-placeholder")
        store.add({
            "id": candidate_id,
            "original_filename": "salt.webp",
            "stored_filename": filename,
            "sha256": "hash-1",
            "perceptual_hash": "ffff0000ffff0000",
            "width": 1000,
            "height": 1000,
            "source": "manufacturer catalogue",
            "rights_status": "licensed",
            "rights_note": "Permission reference PERM-01",
            "suggested_product_id": "master-1",
        })
        store.update_status(
            candidate_id,
            "approved_for_export",
            rights_status="licensed",
            rights_note="Permission reference PERM-01",
            suggested_product_id="master-1",
        )

        response = client.post(
            f"/api/v1/images/candidates/{candidate_id}/review",
            data={"action": "mark_published", "product_id": "master-1"},
            headers={"X-Rivo-Engine-Key": "admin-secret"},
        )
        assert response.status_code == 200
        assert response.json()["candidate"]["status"] == "published"
    finally:
        get_settings.cache_clear()


def test_pending_candidate_cannot_be_marked_published(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCAL_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("RIVO_ENGINE_ADMIN_KEY", "admin-secret")
    get_settings.cache_clear()

    class FakeCatalogue:
        async def fetch_product_by_id(self, product_id):
            return {"id": product_id, "name": "Tata Salt 1 kg"}

    monkeypatch.setattr(image_routes, "SupabaseCatalogue", FakeCatalogue)
    try:
        store = CandidateStore()
        candidate_id = "candidate-publish-pending"
        filename = f"{candidate_id}.webp"
        (store.images / filename).write_bytes(b"webp-placeholder")
        store.add({
            "id": candidate_id,
            "original_filename": "salt.webp",
            "stored_filename": filename,
            "sha256": "hash-2",
            "perceptual_hash": "ffff0000ffff0000",
            "width": 1000,
            "height": 1000,
            "source": "manufacturer catalogue",
            "rights_status": "licensed",
            "rights_note": "Permission reference PERM-02",
            "suggested_product_id": "master-1",
        })

        response = client.post(
            f"/api/v1/images/candidates/{candidate_id}/review",
            data={"action": "mark_published", "product_id": "master-1"},
            headers={"X-Rivo-Engine-Key": "admin-secret"},
        )
        assert response.status_code == 409
    finally:
        get_settings.cache_clear()

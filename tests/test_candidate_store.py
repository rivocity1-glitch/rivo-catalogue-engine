from app.core.config import get_settings
from app.services.candidate_store import CandidateStore


def test_candidate_store_create_read_and_review(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCAL_DATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    try:
        store = CandidateStore()
        candidate = {
            "id": "candidate-1",
            "original_filename": "salt.webp",
            "stored_filename": "candidate-1.webp",
            "sha256": "abc123",
            "perceptual_hash": "ffff0000ffff0000",
            "width": 1000,
            "height": 1000,
            "rights_status": "unknown",
        }
        store.add(candidate)
        saved = store.get("candidate-1")
        assert saved is not None
        assert saved["status"] == "pending"

        reviewed = store.update_status(
            "candidate-1",
            "approved_for_export",
            rights_status="permission_granted",
            suggested_product_id="master-1",
        )
        assert reviewed is not None
        assert reviewed["status"] == "approved_for_export"
        assert reviewed["rights_status"] == "permission_granted"
        assert reviewed["suggested_product_id"] == "master-1"
    finally:
        get_settings.cache_clear()

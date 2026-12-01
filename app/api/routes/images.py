import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from app.core.config import get_settings
from app.core.security import require_api_key
from app.services.archive_import import list_archive_images
from app.services.candidate_store import CandidateStore
from app.services.image_processing import perceptually_similar, process_image

router = APIRouter(prefix="/api/v1/images", tags=["image candidates"], dependencies=[Depends(require_api_key)])
ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp"}
ALLOWED_RIGHTS = {"unknown", "licensed", "permission_granted", "public_domain", "internal_asset"}


@router.post("/candidates", status_code=201)
async def create_image_candidate(
    file: UploadFile = File(...),
    source: str | None = Form(default=None),
    source_url: str | None = Form(default=None),
    rights_status: str = Form(default="unknown"),
    rights_note: str | None = Form(default=None),
    suggested_product_id: str | None = Form(default=None),
) -> dict:
    if file.content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(status_code=415, detail="Only JPEG, PNG, and WebP images are accepted.")
    if rights_status not in ALLOWED_RIGHTS:
        raise HTTPException(status_code=422, detail="Invalid image usage-rights status.")
    settings = get_settings()
    raw = await file.read(settings.max_image_upload_bytes + 1)
    if len(raw) > settings.max_image_upload_bytes:
        raise HTTPException(status_code=413, detail="Image exceeds the configured upload limit.")
    try:
        processed = process_image(raw, max_bytes=settings.max_image_upload_bytes, size=settings.image_size)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    store = CandidateStore()
    existing = store.list(limit=5000)
    exact_duplicate = next((item for item in existing if item["sha256"] == processed.sha256), None)
    if exact_duplicate:
        return {"duplicate": True, "duplicate_type": "exact", "existing_candidate": exact_duplicate}
    near_duplicate = next((item for item in existing if perceptually_similar(item["perceptual_hash"], processed.perceptual_hash)), None)

    candidate_id = str(uuid.uuid4())
    stored_filename = f"{candidate_id}.webp"
    (store.images / stored_filename).write_bytes(processed.content)
    candidate = store.add({
        "id": candidate_id,
        "original_filename": Path(file.filename or "upload").name[:180],
        "stored_filename": stored_filename,
        "sha256": processed.sha256,
        "perceptual_hash": processed.perceptual_hash,
        "width": processed.width,
        "height": processed.height,
        "source": source,
        "source_url": source_url,
        "rights_status": rights_status,
        "rights_note": rights_note,
        "suggested_product_id": suggested_product_id,
        "metadata": {
            "original_content_type": file.content_type,
            "near_duplicate_id": near_duplicate["id"] if near_duplicate else None,
        },
    })
    return {
        "candidate": candidate,
        "near_duplicate": near_duplicate,
        "message": "Image staged for review; it has not been published to the shared catalogue.",
    }


@router.get("/candidates")
def list_image_candidates(status: str | None = None, limit: int = 100) -> dict:
    if limit < 1 or limit > 500:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 500.")
    return {"results": CandidateStore().list(status=status, limit=limit)}


@router.get("/candidates/{candidate_id}/file")
def get_candidate_file(candidate_id: str):
    store = CandidateStore()
    candidate = store.get(candidate_id)
    if not candidate:
        raise HTTPException(status_code=404, detail="Candidate not found.")
    path = store.images / candidate["stored_filename"]
    if not path.is_file() or path.parent.resolve() != store.images.resolve():
        raise HTTPException(status_code=404, detail="Candidate image file not found.")
    return FileResponse(path, media_type="image/webp", filename=f"{candidate_id}.webp")


@router.post("/archives/inspect")
async def inspect_zip_archive(file: UploadFile = File(...)) -> dict:
    if not (file.filename or "").lower().endswith(".zip"):
        raise HTTPException(status_code=415, detail="Upload ZIP. Extract 7z archives locally with 7-Zip first.")
    raw = await file.read(100 * 1024 * 1024 + 1)
    if len(raw) > 100 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="ZIP archive exceeds the 100 MB upload limit.")
    try:
        entries = list_archive_images(raw)
    except (ValueError, OSError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"image_count": len(entries), "images": entries}


@router.post("/candidates/{candidate_id}/review")
def review_image_candidate(
    candidate_id: str,
    action: str = Form(...),
    rights_status: str | None = Form(default=None),
    rights_note: str | None = Form(default=None),
    product_id: str | None = Form(default=None),
) -> dict:
    if action not in {"approve_for_export", "reject"}:
        raise HTTPException(status_code=422, detail="action must be approve_for_export or reject.")
    if action == "approve_for_export":
        if rights_status not in {"licensed", "permission_granted", "public_domain", "internal_asset"}:
            raise HTTPException(status_code=422, detail="Verified usage rights are required.")
        if not product_id:
            raise HTTPException(status_code=422, detail="product_id is required before approval.")
    store = CandidateStore()
    if not store.get(candidate_id):
        raise HTTPException(status_code=404, detail="Candidate not found.")
    updated = store.update_status(
        candidate_id,
        "approved_for_export" if action == "approve_for_export" else "rejected",
        rights_status=rights_status,
        rights_note=rights_note,
        suggested_product_id=product_id,
    )
    return {
        "candidate": updated,
        "message": (
            "Approved for controlled export; not yet written to Supabase."
            if action == "approve_for_export" else "Candidate rejected."
        ),
    }

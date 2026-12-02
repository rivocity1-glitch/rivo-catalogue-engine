import csv
import io
import mimetypes
import os
import re
import tempfile
import uuid
import zipfile
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask
from starlette.datastructures import Headers

from app.core.config import get_settings
from app.core.security import require_admin_api_key
from app.services.archive_import import list_archive_images
from app.services.candidate_store import CandidateStore
from app.services.image_processing import perceptually_similar, process_image
from app.services.matching import rank_matches
from app.services.safe_download import download_authorized_image
from app.services.supabase_catalogue import CatalogueNotConfigured, SupabaseCatalogue

router = APIRouter(prefix="/api/v1/images", tags=["image candidates"], dependencies=[Depends(require_admin_api_key)])
ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp"}


class ImageUrlBatchRequest(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=100)
    source: str | None = None
    rights_status: str = "unknown"
    rights_note: str | None = None


class ProductImageDiscoveryRequest(BaseModel):
    product_id: str = Field(min_length=1, max_length=100)
    limit: int = Field(default=6, ge=1, le=10)


@router.post("/discover", status_code=201)
async def discover_product_images(payload: ProductImageDiscoveryRequest) -> dict:
    """Search the web for images for one existing master product and stage review candidates."""
    settings = get_settings()
    if not settings.serpapi_api_key:
        raise HTTPException(
            status_code=503,
            detail="Automatic image discovery is not configured. Set SERPAPI_API_KEY in the Engine environment.",
        )
    try:
        catalogue = SupabaseCatalogue()
        product = await catalogue.fetch_product_by_id(payload.product_id)
    except CatalogueNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Could not load master product: {exc}") from exc
    if not product:
        raise HTTPException(status_code=404, detail="Master product not found.")

    parts = [
        str(product.get("brand") or ""),
        str(product.get("name") or ""),
        str(product.get("weight") or ""),
        "product packaging",
    ]
    query = " ".join(part.strip() for part in parts if part.strip())
    try:
        async with httpx.AsyncClient(timeout=25.0, follow_redirects=False, trust_env=False) as client:
            response = await client.get(
                "https://serpapi.com/search.json",
                params={
                    "engine": "google_images",
                    "q": query,
                    "api_key": settings.serpapi_api_key,
                    "ijn": "0",
                },
            )
        response.raise_for_status()
        search_data = response.json()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Image search provider failed: {exc}") from exc

    image_results = search_data.get("images_results") or []
    staged = []
    skipped = []
    seen_urls: set[str] = set()
    for result in image_results:
        if len(staged) >= payload.limit:
            break
        image_url = str(result.get("original") or "").strip()
        if not image_url or image_url in seen_urls:
            continue
        seen_urls.add(image_url)
        try:
            raw, content_type, filename = await download_authorized_image(
                url=image_url,
                allowed_hosts=None,
                max_bytes=settings.max_image_upload_bytes,
                timeout_seconds=settings.image_source_timeout_seconds,
            )
            source_name = str(result.get("source") or "Web image result")[:160]
            upload = UploadFile(
                file=io.BytesIO(raw),
                filename=filename or f"product-image-{len(staged) + 1}.jpg",
                headers=Headers({"content-type": content_type}),
            )
            candidate_result = await _stage_image(
                upload,
                source=f"Google Images via SerpAPI — {source_name}",
                source_url=image_url,
                rights_status="unknown",
                rights_note="Automatically discovered. Admin must verify usage rights before approval.",
                suggested_product_id=payload.product_id,
                metadata_extra={
                    "discovery_title": str(result.get("title") or "")[:240],
                    "source_page_url": str(result.get("link") or "")[:1000],
                    "product_name": str(product.get("name") or "")[:240],
                    "product_brand": str(product.get("brand") or "")[:120],
                    "original_width": result.get("original_width"),
                    "original_height": result.get("original_height"),
                },
            )
            if candidate_result.get("candidate"):
                staged.append({
                    "title": str(result.get("title") or "")[:240],
                    "source_page_url": result.get("link"),
                    "width": result.get("original_width"),
                    "height": result.get("original_height"),
                    **candidate_result,
                })
            elif candidate_result.get("duplicate"):
                skipped.append({
                    "title": str(result.get("title") or "")[:240],
                    "reason": "Duplicate image already exists in the review queue.",
                    "existing_candidate": candidate_result.get("existing_candidate"),
                })
        except Exception as exc:
            skipped.append({
                "title": str(result.get("title") or "")[:240],
                "reason": str(exc)[:300],
            })

    return {
        "product": {
            "id": product["id"],
            "name": product.get("name"),
            "brand": product.get("brand"),
            "weight": product.get("weight"),
        },
        "query": query,
        "provider_results": len(image_results),
        "staged": len(staged),
        "skipped": len(skipped),
        "candidates": staged,
        "skipped_results": skipped,
        "message": "Images are staged for Admin review only. Nothing has been approved or published.",
    }


async def _stage_image(
    file: UploadFile,
    source: str | None,
    source_url: str | None,
    rights_status: str,
    rights_note: str | None,
    suggested_product_id: str | None,
    metadata_extra: dict | None = None,
) -> dict:
    if file.content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(status_code=415, detail="Only JPEG, PNG, and WebP images are accepted.")
    if rights_status not in {"unknown", "licensed", "permission_granted", "public_domain", "internal_asset"}:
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
            **(metadata_extra or {}),
        },
    })
    return {"candidate": candidate, "near_duplicate": near_duplicate, "duplicate": False}


@router.post("/collect-url", status_code=201)
async def collect_image_from_url(
    url: str = Form(...),
    source: str | None = Form(default=None),
    rights_status: str = Form(default="unknown"),
    rights_note: str | None = Form(default=None),
    suggested_product_id: str | None = Form(default=None),
) -> dict:
    if rights_status not in {"unknown", "licensed", "permission_granted", "public_domain", "internal_asset"}:
        raise HTTPException(status_code=422, detail="Invalid image usage-rights status.")
    settings = get_settings()
    allowed_hosts = {
        host.strip().casefold()
        for host in settings.image_source_allowed_hosts.split(",")
        if host.strip()
    }
    if not allowed_hosts:
        raise HTTPException(
            status_code=503,
            detail="No image source hosts are configured. Set IMAGE_SOURCE_ALLOWED_HOSTS first.",
        )
    try:
        raw, content_type, filename = await download_authorized_image(
            url=url,
            allowed_hosts=allowed_hosts,
            max_bytes=settings.max_image_upload_bytes,
            timeout_seconds=settings.image_source_timeout_seconds,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Image source download failed: {exc}") from exc

    upload = UploadFile(
        file=io.BytesIO(raw),
        filename=filename,
        headers=Headers({"content-type": content_type}),
    )
    result = await _stage_image(
        upload,
        source=source or "approved-url-source",
        source_url=url,
        rights_status=rights_status,
        rights_note=rights_note,
        suggested_product_id=suggested_product_id,
    )
    return {
        **result,
        "message": "Downloaded image staged for review; it has not been published to the shared catalogue.",
    }


@router.post("/collect-urls", status_code=201)
async def collect_image_urls_batch(payload: ImageUrlBatchRequest) -> dict:
    results = []
    for url in payload.urls:
        try:
            results.append(await collect_image_from_url(
                url=url,
                source=payload.source,
                rights_status=payload.rights_status,
                rights_note=payload.rights_note,
                suggested_product_id=None,
            ))
        except HTTPException as exc:
            results.append({"url": url, "error": exc.detail, "status_code": exc.status_code})
    return {
        "processed": len(results),
        "staged": sum(1 for item in results if item.get("candidate")),
        "duplicates": sum(1 for item in results if item.get("duplicate")),
        "failed": sum(1 for item in results if item.get("error")),
        "results": results,
    }


@router.post("/candidates", status_code=201)
async def create_image_candidate(
    file: UploadFile = File(...),
    source: str | None = Form(default=None),
    source_url: str | None = Form(default=None),
    rights_status: str = Form(default="unknown"),
    rights_note: str | None = Form(default=None),
    suggested_product_id: str | None = Form(default=None),
) -> dict:
    result = await _stage_image(file, source, source_url, rights_status, rights_note, suggested_product_id)
    if result.get("duplicate"):
        return result
    return {
        **result,
        "message": "Image staged for review; it has not been published to the shared catalogue.",
    }


@router.post("/candidates/batch", status_code=201)
async def create_image_candidates_batch(
    files: list[UploadFile] = File(...),
    source: str | None = Form(default=None),
    rights_status: str = Form(default="unknown"),
    rights_note: str | None = Form(default=None),
) -> dict:
    if not files or len(files) > 100:
        raise HTTPException(status_code=422, detail="Upload between 1 and 100 image files per batch.")
    known_total = sum(file.size or 0 for file in files)
    if known_total > 100 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Batch upload exceeds the 100 MB total limit.")
    results = []
    for file in files:
        try:
            results.append(await _stage_image(file, source, None, rights_status, rights_note, None))
        except HTTPException as exc:
            results.append({
                "filename": file.filename,
                "error": exc.detail,
                "status_code": exc.status_code,
            })
    return {
        "processed": len(results),
        "created": sum(1 for item in results if item.get("candidate")),
        "duplicates": sum(1 for item in results if item.get("duplicate")),
        "failed": sum(1 for item in results if item.get("error")),
        "results": results,
    }


@router.get("/export")
def export_approved_image_bundle():
    store = CandidateStore()
    candidates = store.list(status="approved_for_export", limit=5000)
    if not candidates:
        raise HTTPException(status_code=404, detail="There are no approved image candidates to export.")

    export_rows = []
    validated = []
    for candidate in candidates:
        product_id = str(candidate.get("suggested_product_id") or "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", product_id):
            continue
        if candidate.get("rights_status") not in {"licensed", "permission_granted", "public_domain", "internal_asset"}:
            continue
        if not (candidate.get("rights_note") or "").strip():
            continue
        if not (candidate.get("source") or candidate.get("source_url")):
            continue
        image_path = store.images / candidate["stored_filename"]
        if not image_path.is_file() or image_path.parent.resolve() != store.images.resolve():
            raise HTTPException(
                status_code=409,
                detail=f"Approved image file is missing for candidate {candidate['id']}.",
            )
        archive_name = f"images/{product_id}/{candidate['id']}.webp"
        validated.append((candidate, image_path, archive_name))
        export_rows.append({
            "product_id": product_id,
            "candidate_id": candidate["id"],
            "archive_path": archive_name,
            "original_filename": candidate["original_filename"],
            "sha256": candidate["sha256"],
            "source": candidate.get("source") or "",
            "source_url": candidate.get("source_url") or "",
            "rights_status": candidate["rights_status"],
            "rights_note": candidate.get("rights_note") or "",
        })

    if not validated:
        raise HTTPException(
            status_code=409,
            detail="No candidates meet the export requirements: product ID, source, verified rights status, and evidence note.",
        )

    temp = tempfile.NamedTemporaryFile(prefix="rivo-approved-images-", suffix=".zip", delete=False)
    temp_path = temp.name
    temp.close()
    try:
        with zipfile.ZipFile(temp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            manifest = io.StringIO(newline="")
            writer = csv.DictWriter(
                manifest,
                fieldnames=[
                    "product_id", "candidate_id", "archive_path", "original_filename",
                    "sha256", "source", "source_url", "rights_status", "rights_note",
                ],
            )
            writer.writeheader()
            writer.writerows(export_rows)
            archive.writestr("manifest.csv", manifest.getvalue().encode("utf-8-sig"))
            for _, image_path, archive_name in validated:
                archive.write(image_path, archive_name)
    except Exception:
        os.unlink(temp_path)
        raise

    return FileResponse(
        temp_path,
        media_type="application/zip",
        filename="rivo-approved-master-images.zip",
        background=BackgroundTask(os.unlink, temp_path),
    )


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


@router.post("/candidates/{candidate_id}/suggest-match")
async def suggest_candidate_product_match(candidate_id: str) -> dict:
    store = CandidateStore()
    candidate = store.get(candidate_id)
    if not candidate:
        raise HTTPException(status_code=404, detail="Candidate not found.")
    filename_stem = Path(candidate["original_filename"]).stem
    query_name = re.sub(r"[_-]+", " ", filename_stem)
    try:
        catalogue = SupabaseCatalogue()
        products = await catalogue.fetch_products(limit=10000)
        aliases = await catalogue.fetch_aliases()
        matches = rank_matches({"name": query_name}, products, aliases, 10)
        linked_product_id = candidate.get("suggested_product_id")
        if linked_product_id:
            linked_product = await catalogue.fetch_product_by_id(str(linked_product_id))
            if linked_product:
                linked_match = {
                    "product_id": linked_product["id"],
                    "name": linked_product.get("name") or "",
                    "brand": linked_product.get("brand"),
                    "confidence": 100,
                    "match_type": "discovery_product",
                    "reasons": ["Image discovery was requested for this exact master product."],
                }
                matches = [linked_match] + [item for item in matches if item.get("product_id") != linked_product_id]
        return {
            "candidate_id": candidate_id,
            "filename_query": query_name,
            "matches": matches,
        }
    except CatalogueNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/archives/import", status_code=201)
async def import_zip_archive(
    file: UploadFile = File(...),
    rights_status: str = Form(default="unknown"),
    rights_note: str | None = Form(default=None),
) -> dict:
    if not (file.filename or "").lower().endswith(".zip"):
        raise HTTPException(status_code=415, detail="Upload ZIP. Extract 7z archives locally with 7-Zip first.")
    raw = await file.read(100 * 1024 * 1024 + 1)
    if len(raw) > 100 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="ZIP archive exceeds the 100 MB upload limit.")
    try:
        entries = list_archive_images(raw)
        if len(entries) > 100:
            raise ValueError("A single archive import is limited to 100 images.")
        archive = zipfile.ZipFile(io.BytesIO(raw))
    except (ValueError, OSError, zipfile.BadZipFile) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    results = []
    for entry in entries:
        try:
            with archive.open(entry["archive_path"]) as image_file:
                image_bytes = image_file.read(get_settings().max_image_upload_bytes + 1)
            if len(image_bytes) > get_settings().max_image_upload_bytes:
                results.append({"filename": entry["filename"], "error": "Image exceeds the configured upload limit."})
                continue
            content_type = mimetypes.guess_type(entry["filename"])[0] or "application/octet-stream"
            upload = UploadFile(
                file=io.BytesIO(image_bytes),
                filename=entry["filename"],
                headers=Headers({"content-type": content_type}),
            )
            result = await _stage_image(
                upload,
                source=f"archive:{Path(file.filename or 'upload.zip').name}",
                source_url=None,
                rights_status=rights_status,
                rights_note=rights_note,
                suggested_product_id=None,
            )
            results.append({"filename": entry["filename"], **result})
        except HTTPException as exc:
            results.append({"filename": entry["filename"], "error": exc.detail, "status_code": exc.status_code})
        except Exception as exc:
            results.append({"filename": entry["filename"], "error": str(exc), "status_code": 422})
    archive.close()
    return {
        "archive": Path(file.filename or "upload.zip").name,
        "processed": len(results),
        "created": sum(1 for item in results if item.get("candidate")),
        "duplicates": sum(1 for item in results if item.get("duplicate")),
        "failed": sum(1 for item in results if item.get("error")),
        "results": results,
    }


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
async def review_image_candidate(
    candidate_id: str,
    action: str = Form(...),
    rights_status: str | None = Form(default=None),
    rights_note: str | None = Form(default=None),
    product_id: str | None = Form(default=None),
) -> dict:
    if action not in {"approve_for_export", "reject", "mark_published"}:
        raise HTTPException(
            status_code=422,
            detail="action must be approve_for_export, reject, or mark_published.",
        )

    store = CandidateStore()
    candidate = store.get(candidate_id)
    if not candidate:
        raise HTTPException(status_code=404, detail="Candidate not found.")

    if action == "reject":
        updated = store.update_status(candidate_id, "rejected")
        return {"candidate": updated, "message": "Candidate rejected."}

    if action == "mark_published":
        if candidate.get("status") != "approved_for_export":
            raise HTTPException(status_code=409, detail="Candidate must be approved before it can be marked published.")
        if not product_id or product_id != candidate.get("suggested_product_id"):
            raise HTTPException(status_code=422, detail="The published master product must match the approved product.")
        if candidate.get("rights_status") not in {"licensed", "permission_granted", "public_domain", "internal_asset"}:
            raise HTTPException(status_code=422, detail="Candidate does not have verified usage rights.")
        if not (candidate.get("rights_note") or "").strip():
            raise HTTPException(status_code=422, detail="Candidate is missing its usage-rights evidence note.")
        if not (candidate.get("source") or candidate.get("source_url")):
            raise HTTPException(status_code=422, detail="Candidate is missing its source record.")
        candidate_file = store.images / candidate["stored_filename"]
        if not candidate_file.is_file():
            raise HTTPException(status_code=404, detail="Candidate image file is missing.")
        try:
            product = await SupabaseCatalogue().fetch_product_by_id(product_id)
        except CatalogueNotConfigured as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        if not product:
            raise HTTPException(status_code=404, detail="The selected master product no longer exists.")
        updated = store.update_status(candidate_id, "published")
        return {
            "candidate": updated,
            "message": "Candidate marked published after the Admin application confirmed the Supabase write.",
        }

    if rights_status not in {"licensed", "permission_granted", "public_domain", "internal_asset"}:
        raise HTTPException(status_code=422, detail="Verified usage rights are required.")
    if not rights_note or not rights_note.strip():
        raise HTTPException(status_code=422, detail="Add a note or evidence reference for the usage rights.")
    if not product_id:
        raise HTTPException(status_code=422, detail="product_id is required before approval.")
    try:
        product = await SupabaseCatalogue().fetch_product_by_id(product_id)
    except CatalogueNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    if not product:
        raise HTTPException(status_code=404, detail="The selected master product does not exist.")

    candidate_file = store.images / candidate["stored_filename"]
    if not candidate_file.is_file():
        raise HTTPException(status_code=404, detail="Candidate image file is missing.")
    if not candidate.get("source") and not candidate.get("source_url"):
        raise HTTPException(status_code=422, detail="Record the image source before approval.")

    updated = store.update_status(
        candidate_id,
        "approved_for_export",
        rights_status=rights_status,
        rights_note=rights_note,
        suggested_product_id=product_id,
    )
    return {
        "candidate": updated,
        "message": "Candidate approved for controlled publication; it has not yet been written to Supabase.",
    }

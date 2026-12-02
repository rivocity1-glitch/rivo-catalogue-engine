import asyncio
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


class ProductImageDiscoveryRequest(BaseModel):
    product_id: str = Field(min_length=1, max_length=100)
    limit: int = Field(default=6, ge=1, le=10)


class ProductImageDiscoveryBatchRequest(BaseModel):
    product_ids: list[str] = Field(min_length=1, max_length=100)
    limit_per_product: int = Field(default=3, ge=1, le=6)


class ImageUrlBatchRequest(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=100)
    source: str | None = None
    rights_status: str = "unknown"
    rights_note: str | None = None


async def _stage_image(
    file: UploadFile,
    source: str | None,
    source_url: str | None,
    rights_status: str,
    rights_note: str | None,
    suggested_product_id: str | None,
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
        },
    })
    return {"candidate": candidate, "near_duplicate": near_duplicate, "duplicate": False}



async def _discover_wikimedia_commons(product: dict, limit: int) -> dict:
    """Search Wikimedia Commons for openly documented image candidates."""
    terms = " ".join(
        str(value).strip()
        for value in (product.get("brand"), product.get("name"), product.get("weight"))
        if value and str(value).strip()
    )
    if not terms:
        return {"provider": "wikimedia_commons", "status": "skipped", "reason": "Product has no searchable name."}
    try:
        async with httpx.AsyncClient(
            timeout=15.0,
            follow_redirects=False,
            headers={"User-Agent": "RivoCityCatalogue/1.0 (product-image-discovery)"},
        ) as client:
            response = await client.get(
                "https://commons.wikimedia.org/w/api.php",
                params={
                    "action": "query",
                    "generator": "search",
                    "gsrsearch": "filetype:bitmap " + terms,
                    "gsrnamespace": "6",
                    "gsrlimit": str(min(limit, 5)),
                    "prop": "imageinfo",
                    "iiprop": "url|extmetadata",
                    "iiurlwidth": "1200",
                    "format": "json",
                },
            )
            response.raise_for_status()
            payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        return {"provider": "wikimedia_commons", "status": "failed", "reason": str(exc)[:240]}

    pages = (payload.get("query") or {}).get("pages") or {}
    settings = get_settings()
    allowed_hosts = {
        host.strip().casefold()
        for host in settings.image_source_allowed_hosts.split(",")
        if host.strip()
    }
    allowed_hosts.add("upload.wikimedia.org")
    results = []
    for page in list(pages.values())[:limit]:
        info_list = page.get("imageinfo") or []
        if not info_list:
            continue
        info = info_list[0]
        image_url = info.get("thumburl") or info.get("url")
        if not isinstance(image_url, str) or not image_url:
            continue
        metadata = info.get("extmetadata") or {}
        def meta_value(key: str) -> str:
            value = metadata.get(key) or {}
            return str(value.get("value") or "").strip()[:300] if isinstance(value, dict) else ""
        license_name = meta_value("LicenseShortName") or "Not specified"
        license_url = meta_value("LicenseUrl")
        artist = meta_value("Artist") or "Not specified"
        file_title = str(page.get("title") or "Wikimedia Commons file")
        try:
            raw, content_type, filename = await download_authorized_image(
                url=image_url,
                allowed_hosts=allowed_hosts,
                max_bytes=settings.max_image_upload_bytes,
                timeout_seconds=settings.image_source_timeout_seconds,
            )
            upload = UploadFile(
                file=io.BytesIO(raw),
                filename=filename,
                headers=Headers({"content-type": content_type}),
            )
            result = await _stage_image(
                upload,
                source="wikimedia_commons",
                source_url=image_url,
                rights_status="unknown",
                rights_note=(
                    "Commons candidate; verify product identity and licence before commercial use. "
                    + "Licence: " + license_name + ". Creator: " + artist
                    + (". Licence URL: " + license_url if license_url else "")
                ),
                suggested_product_id=str(product["id"]),
            )
            result["commons_file_title"] = file_title
            result["license_name"] = license_name
            result["license_url"] = license_url
            results.append(result)
        except (ValueError, HTTPException, httpx.HTTPError) as exc:
            results.append({"file_title": file_title, "source_url": image_url, "error": str(exc)[:240]})
    return {
        "provider": "wikimedia_commons",
        "status": "completed" if results else "no_images",
        "query": terms,
        "results": results,
        "staged": sum(1 for item in results if item.get("candidate")),
        "duplicates": sum(1 for item in results if item.get("duplicate")),
        "failed": sum(1 for item in results if item.get("error")),
    }


async def _discover_open_food_facts(product: dict, limit: int) -> dict:
    """Fetch barcode-matched product images from Open Food Facts; never approves them."""
    barcode = re.sub(r"[^0-9]", "", str(product.get("barcode") or ""))
    if not barcode:
        return {"provider": "open_food_facts", "status": "skipped", "reason": "Product has no barcode."}

    api_url = "https://world.openfoodfacts.org/api/v2/product/" + barcode
    params = {"fields": "code,status,product_name,brands,image_front_url,image_url,selected_images"}
    try:
        async with httpx.AsyncClient(
            timeout=12.0,
            follow_redirects=False,
            headers={"User-Agent": "RivoCityCatalogue/1.0 (product-image-discovery)"},
        ) as client:
            response = await client.get(api_url, params=params)
            response.raise_for_status()
            payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        return {"provider": "open_food_facts", "status": "failed", "reason": str(exc)[:240]}

    if payload.get("status") != 1 or not isinstance(payload.get("product"), dict):
        return {"provider": "open_food_facts", "status": "not_found", "barcode": barcode}

    off_product = payload["product"]
    returned_code = re.sub(r"[^0-9]", "", str(off_product.get("code") or payload.get("code") or ""))
    if returned_code != barcode:
        return {"provider": "open_food_facts", "status": "rejected", "reason": "Barcode did not match."}

    urls: list[str] = []
    for candidate in (off_product.get("image_front_url"), off_product.get("image_url")):
        if isinstance(candidate, str) and candidate and candidate not in urls:
            urls.append(candidate)
    selected = off_product.get("selected_images")
    if isinstance(selected, dict):
        for view in ("front", "ingredients", "nutrition", "packaging"):
            entry = selected.get(view)
            if isinstance(entry, dict) and isinstance(entry.get("display"), dict):
                display = entry["display"]
                candidate = display.get("en") or next(iter(display.values()), None)
                if isinstance(candidate, str) and candidate and candidate not in urls:
                    urls.append(candidate)

    settings = get_settings()
    allowed_hosts = {
        host.strip().casefold()
        for host in settings.image_source_allowed_hosts.split(",")
        if host.strip()
    }
    allowed_hosts.add("images.openfoodfacts.org")
    results = []
    for image_url in urls[:limit]:
        try:
            raw, content_type, filename = await download_authorized_image(
                url=image_url,
                allowed_hosts=allowed_hosts,
                max_bytes=settings.max_image_upload_bytes,
                timeout_seconds=settings.image_source_timeout_seconds,
            )
            upload = UploadFile(
                file=io.BytesIO(raw),
                filename=filename,
                headers=Headers({"content-type": content_type}),
            )
            result = await _stage_image(
                upload,
                source="open_food_facts",
                source_url=image_url,
                rights_status="unknown",
                rights_note=(
                    "Open Food Facts candidate. Verify image-specific licence and attribution "
                    "requirements before commercial publication."
                ),
                suggested_product_id=str(product["id"]),
            )
            results.append(result)
        except (ValueError, HTTPException, httpx.HTTPError) as exc:
            results.append({"source_url": image_url, "error": str(exc)[:240]})

    return {
        "provider": "open_food_facts",
        "status": "completed" if results else "no_images",
        "barcode": barcode,
        "product_name": off_product.get("product_name"),
        "source_page_url": "https://world.openfoodfacts.org/product/" + barcode,
        "results": results,
        "staged": sum(1 for item in results if item.get("candidate")),
        "duplicates": sum(1 for item in results if item.get("duplicate")),
        "failed": sum(1 for item in results if item.get("error")),
    }


@router.post("/discover", status_code=200)
async def discover_product_images(payload: ProductImageDiscoveryRequest) -> dict:
    """Discover candidate images from free, barcode-indexed product data."""
    try:
        catalogue = SupabaseCatalogue()
        product = await catalogue.fetch_product_by_id(payload.product_id)
    except CatalogueNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Catalogue lookup failed: " + str(exc)[:300]) from exc
    if not product:
        raise HTTPException(status_code=404, detail="Master product was not found.")
    source_results = await asyncio.gather(
        _discover_open_food_facts(product, payload.limit),
        _discover_wikimedia_commons(product, min(payload.limit, 5)),
    )
    return {
        "product": {
            "id": product.get("id"),
            "name": product.get("name"),
            "brand": product.get("brand"),
            "barcode": product.get("barcode"),
        },
        "sources": source_results,
        "staged": sum(item.get("staged", 0) for item in source_results),
        "duplicates": sum(item.get("duplicates", 0) for item in source_results),
        "failed": sum(item.get("failed", 0) for item in source_results),
        "message": "Candidates are staged for Admin review only. No image was approved or published.",
    }


@router.post("/discover/batch", status_code=200)
async def discover_product_images_batch(payload: ProductImageDiscoveryBatchRequest) -> dict:
    """Process up to 100 master products sequentially to respect free-source limits."""
    semaphore = asyncio.Semaphore(3)

    async def process_one(product_id: str) -> dict:
        async with semaphore:
            try:
                return await discover_product_images(
                    ProductImageDiscoveryRequest(product_id=product_id, limit=payload.limit_per_product)
                )
            except HTTPException as exc:
                return {"product_id": product_id, "error": exc.detail, "status_code": exc.status_code}

    results = await asyncio.gather(*(process_one(product_id) for product_id in payload.product_ids))
    return {
        "processed": len(results),
        "staged": sum(item.get("staged", 0) for item in results),
        "duplicates": sum(item.get("duplicates", 0) for item in results),
        "failed": sum(item.get("failed", 0) + (1 if item.get("error") else 0) for item in results),
        "results": results,
    }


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

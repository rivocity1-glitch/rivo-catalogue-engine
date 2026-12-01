from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from app.core.security import require_vendor_api_key
from app.services.candidate_store import CandidateStore
from app.services.csv_import import parse_product_csv
from app.services.matching import match_decision, rank_matches
from app.services.normalization import normalize_text
from app.services.supabase_catalogue import CatalogueNotConfigured, SupabaseCatalogue

router = APIRouter(prefix="/api/v1/imports", tags=["imports"], dependencies=[Depends(require_vendor_api_key)])


@router.post("/csv")
async def match_csv_import(file: UploadFile = File(...)) -> dict:
    if not (file.filename or "").lower().endswith(".csv"):
        raise HTTPException(status_code=415, detail="Upload a CSV file.")
    raw = await file.read(5 * 1024 * 1024 + 1)
    if len(raw) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="CSV exceeds the 5 MB upload limit.")
    try:
        rows = parse_product_csv(raw, max_rows=1000)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    try:
        catalogue = SupabaseCatalogue()
        products = await catalogue.fetch_products(limit=10000)
        aliases = await catalogue.fetch_aliases()
    except CatalogueNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    def image_filename_key(value: str) -> str:
        portable_name = value.replace("\\", "/")
        return normalize_text(Path(portable_name).stem)

    staged_images = CandidateStore().list(limit=5000)
    image_by_filename = {
        image_filename_key(item["original_filename"]): item
        for item in staged_images
    }

    results = []
    for row in rows:
        query = {
            "name": row.get("name"),
            "brand": row.get("brand") or None,
            "barcode": row.get("barcode") or None,
            "sku": row.get("sku") or None,
            "weight": row.get("weight") or None,
        }
        matches = rank_matches(query, products, aliases, 5)
        best = matches[0] if matches else None
        decision = match_decision(matches)
        if decision == "no_confident_match":
            decision = "new_product_candidate"
        image_filename = row.get("image_filename") or ""
        image_candidate = image_by_filename.get(image_filename_key(image_filename)) if image_filename else None
        results.append({
            "row_number": row["row_number"],
            "source": row,
            "best_match": best,
            "matches": matches,
            "decision": decision,
            "image_candidate": (
                {
                    "id": image_candidate["id"],
                    "filename": image_candidate["original_filename"],
                    "status": image_candidate["status"],
                }
                if image_candidate else None
            ),
        })

    return {
        "filename": file.filename,
        "processed": len(results),
        "catalogue_scanned": len(products),
        "matched": sum(1 for row in results if row["decision"] == "auto_link_candidate"),
        "needs_review": sum(1 for row in results if row["decision"] == "admin_review"),
        "new_candidates": sum(1 for row in results if row["decision"] == "new_product_candidate"),
        "image_filename_matches": sum(1 for row in results if row["image_candidate"]),
        "results": results,
        "note": "This endpoint only analyzes and matches rows. It does not create vendor inventory or master products.",
    }

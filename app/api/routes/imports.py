from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from app.core.security import require_api_key
from app.services.csv_import import parse_product_csv
from app.services.matching import rank_matches
from app.services.supabase_catalogue import CatalogueNotConfigured, SupabaseCatalogue

router = APIRouter(prefix="/api/v1/imports", tags=["imports"], dependencies=[Depends(require_api_key)])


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
        decision = (
            "auto_link_candidate" if best and best["confidence"] >= 96
            else "admin_review" if best and best["confidence"] >= 75
            else "new_product_candidate"
        )
        results.append({
            "row_number": row["row_number"],
            "source": row,
            "best_match": best,
            "matches": matches,
            "decision": decision,
        })

    return {
        "filename": file.filename,
        "processed": len(results),
        "catalogue_scanned": len(products),
        "matched": sum(1 for row in results if row["decision"] == "auto_link_candidate"),
        "needs_review": sum(1 for row in results if row["decision"] == "admin_review"),
        "new_candidates": sum(1 for row in results if row["decision"] == "new_product_candidate"),
        "results": results,
        "note": "This endpoint only analyzes and matches rows. It does not create vendor inventory or master products.",
    }

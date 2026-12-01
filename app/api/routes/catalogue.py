from fastapi import APIRouter, Depends, HTTPException

from app.core.security import require_admin_api_key, require_api_key, require_customer_api_key, require_vendor_api_key
from app.schemas.catalogue import ProductMatchBatchRequest, ProductMatchRequest, ProductSearchRequest
from app.services.matching import match_decision, rank_matches
from app.services.supabase_catalogue import CatalogueNotConfigured, SupabaseCatalogue

router = APIRouter(prefix="/api/v1", tags=["catalogue"], dependencies=[Depends(require_api_key)])


async def _load_catalogue():
    catalogue = SupabaseCatalogue()
    products = await catalogue.fetch_products(limit=10000)
    aliases = await catalogue.fetch_aliases()
    return products, aliases


def _decision(matches: list[dict]) -> str:
    return match_decision(matches)


@router.post("/cache/clear", dependencies=[Depends(require_admin_api_key)])
def clear_catalogue_cache() -> dict:
    SupabaseCatalogue.clear_cache()
    return {"status": "cleared"}


@router.get("/diagnostics", dependencies=[Depends(require_admin_api_key)])
async def catalogue_diagnostics() -> dict:
    try:
        checks = await SupabaseCatalogue().diagnose_schema()
        all_ok = all(check["ok"] for check in checks.values())
        return {
            "status": "ready" if all_ok else "schema_check_failed",
            "checks": checks,
            "read_only": True,
        }
    except CatalogueNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/search", dependencies=[Depends(require_customer_api_key)])
async def search_products(payload: ProductSearchRequest) -> dict:
    try:
        products, aliases = await _load_catalogue()
        matches = rank_matches(
            {"name": payload.query, "barcode": payload.query},
            products,
            aliases,
            payload.limit,
        )
        if not payload.include_fuzzy:
            matches = [match for match in matches if match["match_type"] != "fuzzy"]
        return {
            "query": payload.query,
            "count": len(matches),
            "catalogue_scanned": len(products),
            "results": matches,
        }
    except CatalogueNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/matches", dependencies=[Depends(require_vendor_api_key)])
async def match_product(payload: ProductMatchRequest) -> dict:
    try:
        products, aliases = await _load_catalogue()
        matches = rank_matches(payload.model_dump(), products, aliases, 10)
        return {
            "input": payload.model_dump(),
            "catalogue_scanned": len(products),
            "best_match": matches[0] if matches else None,
            "matches": matches,
            "decision": _decision(matches),
        }
    except CatalogueNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/matches/batch", dependencies=[Depends(require_vendor_api_key)])
async def match_products_batch(payload: ProductMatchBatchRequest) -> dict:
    try:
        products, aliases = await _load_catalogue()
        results = []
        for item in payload.products:
            matches = rank_matches(item.model_dump(), products, aliases, 5)
            results.append({
                "input": item.model_dump(),
                "best_match": matches[0] if matches else None,
                "matches": matches,
                "decision": _decision(matches),
            })
        return {
            "processed": len(results),
            "catalogue_scanned": len(products),
            "results": results,
        }
    except CatalogueNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

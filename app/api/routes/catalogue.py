from fastapi import APIRouter, Depends, HTTPException

from app.core.security import require_api_key
from app.schemas.catalogue import ProductMatchBatchRequest, ProductMatchRequest, ProductSearchRequest
from app.services.matching import rank_matches
from app.services.supabase_catalogue import CatalogueNotConfigured, SupabaseCatalogue

router = APIRouter(prefix="/api/v1", tags=["catalogue"], dependencies=[Depends(require_api_key)])


async def _load_catalogue():
    catalogue = SupabaseCatalogue()
    products = await catalogue.fetch_products(limit=10000)
    aliases = await catalogue.fetch_aliases()
    return products, aliases


def _decision(matches: list[dict]) -> str:
    best = matches[0] if matches else None
    if best and best["confidence"] >= 96:
        return "auto_link_candidate"
    if best and best["confidence"] >= 75:
        return "admin_review"
    return "no_confident_match"


@router.post("/search")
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


@router.post("/matches")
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


@router.post("/matches/batch")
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

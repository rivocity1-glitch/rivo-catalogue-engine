from fastapi import APIRouter, Depends, HTTPException

from app.core.security import require_api_key
from app.schemas.catalogue import ProductMatchRequest, ProductSearchRequest
from app.services.matching import rank_matches
from app.services.supabase_catalogue import CatalogueNotConfigured, SupabaseCatalogue

router = APIRouter(prefix="/api/v1", tags=["catalogue"], dependencies=[Depends(require_api_key)])


@router.post("/search")
async def search_products(payload: ProductSearchRequest) -> dict:
    try:
        catalogue = SupabaseCatalogue()
        products = await catalogue.fetch_products(limit=10000)
        aliases = await catalogue.fetch_aliases()
        matches = rank_matches({"name": payload.query}, products, aliases, payload.limit)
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
        catalogue = SupabaseCatalogue()
        products = await catalogue.fetch_products(limit=10000)
        aliases = await catalogue.fetch_aliases()
        matches = rank_matches(payload.model_dump(), products, aliases, 10)
        best = matches[0] if matches else None
        return {
            "input": payload.model_dump(),
            "catalogue_scanned": len(products),
            "best_match": best,
            "matches": matches,
            "decision": (
                "auto_link_candidate" if best and best["confidence"] >= 96
                else "admin_review" if best and best["confidence"] >= 75
                else "no_confident_match"
            ),
        }
    except CatalogueNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

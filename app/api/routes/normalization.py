from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.core.security import require_api_key
from app.services.normalization import normalize_product_name

router = APIRouter(prefix="/api/v1", tags=["normalization"], dependencies=[Depends(require_api_key)])


class NormalizeRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)


@router.post("/normalize")
def normalize_product(payload: NormalizeRequest) -> dict:
    result = normalize_product_name(payload.name)
    return {
        "original": result.original,
        "normalized": result.normalized,
        "tokens": list(result.tokens),
        "pack_value": result.pack_value,
        "pack_unit": result.pack_unit,
    }

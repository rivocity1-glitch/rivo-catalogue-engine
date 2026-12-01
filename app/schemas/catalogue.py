from pydantic import BaseModel, Field


class ProductSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=160)
    limit: int = Field(default=20, ge=1, le=100)
    include_fuzzy: bool = True


class ProductMatchRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    brand: str | None = Field(default=None, max_length=120)
    barcode: str | None = Field(default=None, max_length=80)
    sku: str | None = Field(default=None, max_length=100)
    weight: str | None = Field(default=None, max_length=80)


class ProductMatchBatchRequest(BaseModel):
    products: list[ProductMatchRequest] = Field(min_length=1, max_length=500)


class ImageCandidateApproval(BaseModel):
    product_id: str = Field(min_length=1, max_length=100)
    is_primary: bool = False
    rights_status: str = Field(pattern="^(licensed|permission_granted|public_domain|internal_asset)$")
    rights_note: str | None = Field(default=None, max_length=1000)

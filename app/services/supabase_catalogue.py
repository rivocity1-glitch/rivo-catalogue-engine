import httpx

from app.core.config import get_settings


class CatalogueNotConfigured(RuntimeError):
    pass


class SupabaseCatalogue:
    """Read-only adapter over the existing Rivo catalogue tables.

    Column names here are limited to fields already referenced by the Vendor Portal.
    This adapter intentionally performs no writes or schema changes.
    """

    PRODUCT_COLUMNS = "id,name,brand,category_id,barcode,manufacturer,weight,source_catalogue_id,image_url"
    ALIAS_COLUMNS = "universal_product_id,alias"

    def __init__(self) -> None:
        settings = get_settings()
        if not settings.supabase_url or not settings.supabase_service_role_key:
            raise CatalogueNotConfigured("Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY to enable catalogue search.")
        self.base_url = settings.supabase_url.rstrip("/")
        self.headers = {
            "apikey": settings.supabase_service_role_key,
            "Authorization": f"Bearer {settings.supabase_service_role_key}",
            "Accept": "application/json",
        }

    async def _get(self, table: str, params: dict[str, str]) -> list[dict]:
        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.get(
                f"{self.base_url}/rest/v1/{table}",
                params=params,
                headers=self.headers,
            )
        if response.status_code >= 400:
            raise RuntimeError(f"Supabase read failed for {table}: HTTP {response.status_code} - {response.text[:500]}")
        payload = response.json()
        return payload if isinstance(payload, list) else []

    async def fetch_products(self, query: str | None = None, limit: int = 100) -> list[dict]:
        params = {"select": self.PRODUCT_COLUMNS, "limit": str(limit), "order": "name.asc"}
        if query:
            safe = query.replace("%", "").replace("*", "").replace(",", " ").strip()
            params["or"] = f"(name.ilike.*{safe}*,brand.ilike.*{safe}*,barcode.eq.{safe})"
        return await self._get("universal_products", params)

    async def fetch_aliases(self) -> dict[str, list[str]]:
        rows = await self._get("universal_product_aliases", {"select": self.ALIAS_COLUMNS, "limit": "10000"})
        grouped: dict[str, list[str]] = {}
        for row in rows:
            product_id = str(row.get("universal_product_id") or "")
            alias = row.get("alias")
            if product_id and alias:
                grouped.setdefault(product_id, []).append(str(alias))
        return grouped

    async def fetch_product_by_id(self, product_id: str) -> dict | None:
        rows = await self._get("universal_products", {
            "select": self.PRODUCT_COLUMNS,
            "id": f"eq.{product_id}",
            "limit": "1",
        })
        return rows[0] if rows else None

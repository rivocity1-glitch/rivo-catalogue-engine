import httpx

from app.core.config import get_settings


class CatalogueNotConfigured(RuntimeError):
    pass


class SupabaseCatalogue:
    """Read-only adapter over the existing Rivo master-catalogue tables.

    The selected columns are referenced by the Vendor Portal smart-import flow.
    No database writes or schema changes are performed here.
    """

    PRODUCT_COLUMNS = "id,name,brand,category_id,barcode,manufacturer,weight,source_catalogue_id,image_url"
    ALIAS_COLUMNS = "universal_product_id,alias"
    PAGE_SIZE = 1000
    MAX_ROWS = 10000

    def __init__(self) -> None:
        settings = get_settings()
        if not settings.supabase_url or not settings.supabase_service_role_key:
            raise CatalogueNotConfigured(
                "Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY to enable catalogue search."
            )
        self.base_url = settings.supabase_url.rstrip("/")
        self.headers = {
            "apikey": settings.supabase_service_role_key,
            "Authorization": f"Bearer {settings.supabase_service_role_key}",
            "Accept": "application/json",
        }

    async def _get_page(self, table: str, params: dict[str, str], offset: int) -> list[dict]:
        headers = {**self.headers, "Range-Unit": "items", "Range": f"{offset}-{offset + self.PAGE_SIZE - 1}"}
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(
                f"{self.base_url}/rest/v1/{table}",
                params=params,
                headers=headers,
            )
        if response.status_code >= 400:
            raise RuntimeError(
                f"Supabase read failed for {table}: HTTP {response.status_code} - {response.text[:500]}"
            )
        payload = response.json()
        return payload if isinstance(payload, list) else []

    async def _get_all(self, table: str, columns: str, max_rows: int | None = None) -> list[dict]:
        params = {"select": columns, "order": "name.asc" if table == "universal_products" else "universal_product_id.asc"}
        rows: list[dict] = []
        cap = max_rows or self.MAX_ROWS
        for offset in range(0, cap, self.PAGE_SIZE):
            page = await self._get_page(table, params, offset)
            rows.extend(page)
            if len(page) < self.PAGE_SIZE:
                break
        return rows[:cap]

    async def fetch_products(self, query: str | None = None, limit: int = 10000) -> list[dict]:
        # V1 deliberately ranks locally over the bounded master catalogue. This supports
        # reversed word order and aliases that a simple SQL ilike query would miss.
        return await self._get_all("universal_products", self.PRODUCT_COLUMNS, max_rows=min(limit, self.MAX_ROWS))

    async def fetch_aliases(self) -> dict[str, list[str]]:
        rows = await self._get_all("universal_product_aliases", self.ALIAS_COLUMNS)
        grouped: dict[str, list[str]] = {}
        for row in rows:
            product_id = str(row.get("universal_product_id") or "")
            alias = row.get("alias")
            if product_id and alias:
                grouped.setdefault(product_id, []).append(str(alias))
        return grouped

    async def fetch_product_by_id(self, product_id: str) -> dict | None:
        params = {"select": self.PRODUCT_COLUMNS, "id": f"eq.{product_id}", "limit": "1"}
        rows = await self._get_page("universal_products", params, 0)
        return rows[0] if rows else None

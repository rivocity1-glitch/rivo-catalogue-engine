import re
import time

import httpx

from app.core.config import get_settings


class CatalogueNotConfigured(RuntimeError):
    pass


class SupabaseCatalogue:
    """Read-only adapter over the existing Rivo master-catalogue tables."""

    PRODUCT_COLUMNS = "id,name,brand,category_id,barcode,manufacturer,weight,source_catalogue_id,image_url"
    ALIAS_COLUMNS = "universal_product_id,alias"
    PAGE_SIZE = 1000
    MAX_ROWS = 10000
    CACHE_TTL_SECONDS = 60
    _cache: dict[str, tuple[float, object]] = {}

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

    @classmethod
    def clear_cache(cls) -> None:
        cls._cache.clear()

    @classmethod
    def _cached(cls, key: str):
        entry = cls._cache.get(key)
        if entry and time.monotonic() - entry[0] < cls.CACHE_TTL_SECONDS:
            return entry[1]
        return None

    @classmethod
    def _set_cache(cls, key: str, value: object) -> None:
        cls._cache[key] = (time.monotonic(), value)

    async def _get_page(self, table: str, params: dict[str, str], offset: int) -> list[dict]:
        headers = {
            **self.headers,
            "Range-Unit": "items",
            "Range": f"{offset}-{offset + self.PAGE_SIZE - 1}",
        }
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
        order = "name.asc" if table == "universal_products" else "universal_product_id.asc"
        params = {"select": columns, "order": order}
        rows: list[dict] = []
        cap = max_rows or self.MAX_ROWS
        for offset in range(0, cap, self.PAGE_SIZE):
            page = await self._get_page(table, params, offset)
            rows.extend(page)
            if len(page) < self.PAGE_SIZE:
                break
        return rows[:cap]

    async def fetch_products(self, query: str | None = None, limit: int = 10000) -> list[dict]:
        cached = self._cached("products")
        if cached is not None:
            return cached  # type: ignore[return-value]
        rows = await self._get_all(
            "universal_products",
            self.PRODUCT_COLUMNS,
            max_rows=min(limit, self.MAX_ROWS),
        )
        self._set_cache("products", rows)
        return rows

    async def fetch_aliases(self) -> dict[str, list[str]]:
        cached = self._cached("aliases")
        if cached is not None:
            return cached  # type: ignore[return-value]
        rows = await self._get_all("universal_product_aliases", self.ALIAS_COLUMNS)
        grouped: dict[str, list[str]] = {}
        for row in rows:
            product_id = str(row.get("universal_product_id") or "")
            alias = row.get("alias")
            if product_id and alias:
                grouped.setdefault(product_id, []).append(str(alias))
        self._set_cache("aliases", grouped)
        return grouped

    async def fetch_product_by_id(self, product_id: str) -> dict | None:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", product_id):
            raise ValueError("Master product ID contains unsupported characters.")
        params = {"select": self.PRODUCT_COLUMNS, "id": f"eq.{product_id}", "limit": "1"}
        rows = await self._get_page("universal_products", params, 0)
        return rows[0] if rows else None

    async def diagnose_schema(self) -> dict[str, dict]:
        checks = {
            "universal_products": (
                "id,name,brand,category_id,barcode,manufacturer,weight,source_catalogue_id,"
                "image_url,candidate_image_url,verification_status,data_review_status"
            ),
            "universal_product_aliases": self.ALIAS_COLUMNS,
            "universal_product_images": (
                "id,universal_product_id,image_url,is_primary,source,created_by,created_at"
            ),
        }
        results: dict[str, dict] = {}
        for table, columns in checks.items():
            try:
                await self._get_page(table, {"select": columns, "limit": "1"}, 0)
                results[table] = {"ok": True, "columns_checked": columns.split(",")}
            except Exception as exc:
                results[table] = {"ok": False, "error": str(exc)[:400]}

        bucket = get_settings().master_image_bucket
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                response = await client.get(
                    f"{self.base_url}/storage/v1/bucket/{bucket}",
                    headers=self.headers,
                )
            if response.status_code >= 400:
                results["storage_bucket"] = {
                    "ok": False,
                    "bucket": bucket,
                    "error": f"HTTP {response.status_code}: {response.text[:300]}",
                }
            else:
                bucket_info = response.json()
                is_public = bool(bucket_info.get("public"))
                results["storage_bucket"] = {
                    "ok": is_public,
                    "exists": True,
                    "bucket": bucket,
                    "public": is_public,
                    "security_note": (
                        "Public bucket: objects are readable by anyone with their URL."
                        if is_public
                        else "Private bucket: the current Customer App direct-URL fallback needs signed-URL delivery."
                    ),
                }
        except Exception as exc:
            results["storage_bucket"] = {
                "ok": False,
                "bucket": bucket,
                "error": str(exc)[:400],
            }
        return results

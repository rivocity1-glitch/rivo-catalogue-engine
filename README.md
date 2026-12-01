# Rivo Catalogue Engine

Standalone Python service for RivoCity catalogue search, product normalization, matching, and image-candidate processing.

## Implemented in V1

- FastAPI service and public health endpoint.
- Product-name normalization across Latin and Devanagari text, common Indian retail spelling variants, and canonical pack-size extraction (kg/g and litre/ml).
- Match scoring by barcode, normalized name, aliases, fuzzy name, brand, and pack size; SKU is supported when a source exposes it.
- Read-only, paginated Supabase adapter for the existing `universal_products` and `universal_product_aliases` tables.
- Image upload, validation, EXIF correction, white-background square 1000x1000 WebP conversion, SHA-256 and perceptual duplicate detection.
- Local SQLite staging queue for image candidates (temporary workflow data only).
- Candidate review metadata, image retrieval, and filename-based product suggestions.
- ZIP archive inspection and ingestion (up to 100 images per archive).
- Image URL collection from explicitly allowlisted HTTPS hosts, with redirect blocking and public-IP checks.
- CSV wholesaler import parsing and bulk matching, including exact image-filename association to staged candidates.
- API-key protection for non-health API routes.
- GitHub Actions CI for tests and linting.

## Deliberately not implemented yet

- Writing approved images or aliases to Supabase.
- Supabase Storage bucket creation or policy changes.
- Automatic website crawling. URL collection only downloads user-supplied image URLs from explicitly allowlisted hosts.
- In-service 7z extraction (extract with 7-Zip first, then use the included PowerShell script to create ZIP batches).
- Admin/Vendor/Customer application integration.
- Production deployment and end-to-end verification.

These require live Supabase schema/RLS/Storage verification and image usage-rights confirmation. The engine does not create a second permanent product catalogue.

## Windows setup

Requires Python 3.11+. From the repository root, run:

    .\scripts\setup.ps1
    .\scripts\run.ps1

To package an extracted image folder into ZIP batches of 100:

    .\scripts\package_images.ps1 -SourceFolder "D:\Everest\Extracted" -OutputFolder ".\data\import\image-batches"

To run tests and lint locally:

    .\scripts\check.ps1

Sample synthetic wholesaler file: [examples/wholesaler_demo.csv](examples/wholesaler_demo.csv).

Application integration contract: [docs/INTEGRATION_CONTRACT.md](docs/INTEGRATION_CONTRACT.md).

Admin image-review console: http://127.0.0.1:8000/admin (enter the Admin API key in the page).\n\nAPI docs: http://127.0.0.1:8000/docs

## Configuration

Set `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` in the server's `.env` to enable live catalogue search. Set `IMAGE_SOURCE_ALLOWED_HOSTS` to a comma-separated allowlist of exact HTTPS image-host names before using URL collection. Never place the service-role key in a mobile app or browser bundle. Use separate server-side keys: `RIVO_ENGINE_ADMIN_KEY` for image ingestion/review and diagnostics, `RIVO_ENGINE_VENDOR_KEY` for wholesaler CSV matching, and `RIVO_ENGINE_CUSTOMER_KEY` for customer-facing search. `RIVO_ENGINE_API_KEY` is a shared compatibility fallback; avoid it when role separation is required. Production requires an Admin key or the shared fallback. Remote trusted backends send the selected key as `X-Rivo-Engine-Key`; never embed keys in browser bundles or mobile apps.

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Process health |
| POST | `/api/v1/normalize` | Normalize product name and extract pack size |
| GET | `/api/v1/diagnostics` | Read-only check of required Supabase catalogue tables |
| POST | `/api/v1/cache/clear` | Admin-only refresh of the in-memory catalogue cache |
| POST | `/api/v1/search` | Search/rank approved Supabase catalogue products |
| POST | `/api/v1/matches` | Match one imported/vendor product against the master catalogue |
| POST | `/api/v1/matches/batch` | Match up to 500 imported products in one request |
| POST | `/api/v1/imports/csv` | Parse a wholesaler CSV and suggest master-product matches |
| POST | `/api/v1/images/collect-url` | Download one image from an allowlisted HTTPS URL into staging |
| POST | `/api/v1/images/collect-urls` | Download up to 100 allowlisted image URLs in one batch |
| POST | `/api/v1/images/candidates` | Upload/process an image candidate |
| POST | `/api/v1/images/candidates/batch` | Upload up to 100 loose image files |
| GET | `/api/v1/images/candidates` | List staged candidates |
| GET | `/api/v1/images/export` | Download approved images with source and rights manifest |\n| GET | `/api/v1/images/export` | Download approved images with a rights/source manifest |
| GET | `/api/v1/images/candidates/{id}/file` | Retrieve staged WebP |
| POST | `/api/v1/images/candidates/{id}/suggest-match` | Suggest master products from an image filename |
| POST | `/api/v1/images/candidates/{id}/review` | Approve for controlled export or reject |
| POST | `/api/v1/images/archives/inspect` | Inspect a ZIP for supported image files |
| POST | `/api/v1/images/archives/import` | Process up to 100 images from a ZIP into staging |

## Tests

    pytest
    ruff check .

## Existing Supabase contract observed in Vendor Portal

The existing smart-import pipeline references:
- `universal_products(id,name,brand,category_id,barcode,manufacturer,weight,source_catalogue_id,image_url)`
- `universal_product_aliases(universal_product_id,alias)`
- `universal_product_images(universal_product_id,image_url,is_primary,created_at)`

Search and matching read the first two tables; diagnostics also probes the image table. Before adding writes, verify actual live definitions, constraints, RLS policies, Storage bucket and access policies. Frontend code is not proof of live database permissions.

## Roadmap

1. Verify live Supabase schema and security policies.
2. Add approved image export to the verified master-image bucket and image metadata table.
3. Add safe bulk import from CSV + image archives (including 7z).
4. Add authorized brand/distributor sources where reuse rights permit.
5. Build Admin review screens and integrate Vendor Portal matching and Customer App search.
6. Run end-to-end tests before enabling production traffic.

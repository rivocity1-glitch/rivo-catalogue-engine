# Rivo Catalogue Engine

Standalone Python service for RivoCity catalogue search, product normalization, matching, and image-candidate processing.

## Implemented

- FastAPI service and public health endpoint.
- Product-name normalization across Latin and Devanagari scripts, common Indian retail spelling variants, and canonical pack-size extraction (kg/g and litre/ml).
- Match scoring by barcode, normalized name, aliases, fuzzy name, brand, and pack size.
- Read-only, paginated Supabase adapter for the existing `universal_products` and `universal_product_aliases` tables.
- Image upload, validation, EXIF correction, white-background square 1000x1000 WebP conversion, SHA-256 and perceptual duplicate detection.
- Local SQLite staging queue for image candidates (temporary workflow data only).
- Candidate review metadata, image retrieval, and filename-based product suggestions.
- ZIP archive inspection and ingestion (up to 100 images per archive).
- Product-aware automatic image discovery through SerpAPI Google Images; results are downloaded, processed, deduplicated and staged against the exact master product for Admin review.
- Image URL collection from explicitly allowlisted HTTPS hosts, with redirect blocking and public-IP checks.
- CSV wholesaler import parsing and bulk matching, including exact image-filename association to staged candidates.
- Role-specific API keys for Admin, Vendor and Customer operations.
- Standalone Admin review console, plus an Admin app review/publish queue.
- Supabase Edge Function proxy for authenticated Rivo app calls; Engine keys remain server-side.
- GitHub Actions CI for tests and linting.

## Remaining integration work

- Live customer/vendor RLS and Storage visibility verification; the Customer App fallback is implemented, but the current public-bucket delivery model is not private object access.
- Live Supabase schema, RLS and Storage policy verification.
- Production Engine deployment and secret configuration.
- Full end-to-end verification across Admin, Vendor Portal, Customer App and Supabase.
- Automatic image discovery uses the SerpAPI Google Images API; it does not crawl websites directly. Search results remain unapproved until an Admin verifies the exact product and image usage rights.
- URL collection downloads only user-supplied image URLs from explicitly allowlisted hosts.
- In-service 7z extraction is not enabled. Extract with 7-Zip and use the included PowerShell script to create ZIP batches.

The Engine does not create a second permanent product catalogue. Supabase remains the source of truth for master products, aliases and published image metadata. The Engine's SQLite database is only a local image-candidate staging queue.

## Windows setup

Requires Python 3.11+. From the repository root, run:

    .\scripts\setup.ps1
    .\scripts\run.ps1

To package an extracted image folder into ZIP batches of 100:

    .\scripts\package_images.ps1 -SourceFolder "D:\Everest\Extracted" -OutputFolder ".\data\import\image-batches"

To run the service in Docker with persistent local candidate storage:

    docker compose up --build -d

Deployment requirements: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

To run tests and lint locally:

    .\scripts\check.ps1

Sample synthetic wholesaler file: [examples/wholesaler_demo.csv](examples/wholesaler_demo.csv).

Application integration contract: [docs/INTEGRATION_CONTRACT.md](docs/INTEGRATION_CONTRACT.md).

Supabase access and RLS review: [docs/SUPABASE_SECURITY_REVIEW.md](docs/SUPABASE_SECURITY_REVIEW.md).

Standalone Admin review console: http://127.0.0.1:8000/admin.

API docs: http://127.0.0.1:8000/docs

## Configuration

Set `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` in the Engine server's `.env` to enable catalogue reads and image-candidate product validation. Set `MASTER_IMAGE_BUCKET=product-images` to the existing Rivo Admin image bucket. The diagnostics endpoint checks the required table columns and whether the configured bucket is public. Set `IMAGE_SOURCE_ALLOWED_HOSTS` to a comma-separated allowlist of exact HTTPS image-host names before using manual URL collection. Set `SERPAPI_API_KEY` to enable automatic product image discovery after a product is created in Admin. Discovery candidates are always staged with unknown rights and must be reviewed by an Admin.

Use separate server-side keys:
- `RIVO_ENGINE_ADMIN_KEY` for image ingestion, review and diagnostics.
- `RIVO_ENGINE_VENDOR_KEY` for product matching and wholesaler CSV analysis.
- `RIVO_ENGINE_CUSTOMER_KEY` for customer-facing master-catalogue search.
- `RIVO_ENGINE_API_KEY` is a shared compatibility fallback; avoid it when role separation is required.

Production requires an Admin key or the shared fallback. Trusted backends send the selected key as `X-Rivo-Engine-Key`. Never embed Engine keys or the Supabase service-role key in browser bundles or mobile apps.

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Process health |
| GET | `/admin` | Standalone Admin image review console |
| POST | `/api/v1/normalize` | Normalize product name and extract pack size |
| GET | `/api/v1/diagnostics` | Read-only check of catalogue table columns and configured Storage bucket |
| POST | `/api/v1/cache/clear` | Admin-only refresh of the in-memory catalogue cache |
| POST | `/api/v1/search` | Search/rank approved Supabase catalogue products |
| POST | `/api/v1/matches` | Match one imported/vendor product against the master catalogue |
| POST | `/api/v1/matches/batch` | Match up to 500 imported products in one request |
| POST | `/api/v1/imports/csv` | Parse a wholesaler CSV and suggest master-product matches |
| POST | `/api/v1/images/discover` | Search images for an existing master product and stage candidates for Admin review |\n| POST | `/api/v1/images/collect-url` | Download one image from an allowlisted HTTPS URL into staging |
| POST | `/api/v1/images/collect-urls` | Download up to 100 allowlisted image URLs in one batch |
| POST | `/api/v1/images/candidates` | Upload/process an image candidate |
| POST | `/api/v1/images/candidates/batch` | Upload up to 100 loose image files |
| GET | `/api/v1/images/candidates` | List staged candidates |
| GET | `/api/v1/images/export` | Download approved images with source and rights manifest |
| GET | `/api/v1/images/candidates/{id}/file` | Retrieve staged WebP |
| POST | `/api/v1/images/candidates/{id}/suggest-match` | Suggest master products from an image filename |
| POST | `/api/v1/images/candidates/{id}/review` | Approve, reject, or mark published after Admin confirms Supabase write |
| POST | `/api/v1/images/archives/inspect` | Inspect a ZIP for supported image files |
| POST | `/api/v1/images/archives/import` | Process up to 100 images from a ZIP into staging |

## Tests

    pytest
    ruff check .

## Existing Supabase contract observed in the Rivo apps

The application code references:
- `universal_products(id,name,brand,category_id,barcode,manufacturer,weight,source_catalogue_id,image_url,candidate_image_url,verification_status,data_review_status)`
- `universal_product_aliases(universal_product_id,alias)`
- `universal_product_images(id,universal_product_id,image_url,is_primary,source,created_by,created_at)`
- Storage bucket `product-images` for Admin-managed master images and vendor-owned image objects.

The Engine reads master products and aliases. The Admin app publishes reviewed candidate images to the existing bucket and image metadata table using the authenticated Admin session. Confirm the live schema, bucket visibility and RLS policies before production rollout; repository code is not proof of live database permissions.

## Current integration status

- Vendor Portal Smart Import calls the Engine through the authenticated Supabase Edge Function proxy, with the existing database resolver retained as a temporary fallback if the Engine proxy is unavailable.
- Admin Catalogue Management includes an Engine image-review queue and Supabase publishing flow.
- Customer App store listings and product detail already fall back to approved master images when no vendor-owned image exists; live customer/vendor RLS verification remains outstanding.
- Supabase Edge Function proxy source is in the Admin repository at `supabase/functions/catalogue-engine-proxy`.


# Architecture and Trust Boundaries

## Components

- **Catalogue Engine:** Python API, normalization, match scoring, image validation, duplicate detection, and temporary candidate staging.
- **Supabase:** authoritative storage for approved catalogue products, aliases, and image metadata.
- **Rivo Admin:** human review and approval.
- **Vendor Portal:** sends vendor product data for matching; it does not receive master-image credentials or service-role credentials.
- **Customer App:** displays approved catalogue data through an authorized access path.

## Data ownership

The local SQLite candidate database is an import queue, not a second product catalogue. Approved master products remain in Supabase.

## Current read contract

The Vendor Portal's smart-import pipeline references:
- `universal_products(id,name,brand,category_id,barcode,manufacturer,weight,source_catalogue_id,image_url)`
- `universal_product_aliases(universal_product_id,alias)`

The engine reads these fields only. It does not write catalogue rows or assume unverified constraints.

## Image lifecycle

1. Images enter through an authorized file upload, a ZIP archive, or a user-supplied URL on an exact HTTPS host allowlist.
2. Remote URL collection rejects redirects, non-HTTPS URLs, non-public DNS results, unsupported content types, and oversized responses.
3. File type and size validation.
4. EXIF orientation correction and square WebP processing.
5. Exact and perceptual duplicate detection.
6. Source and usage-rights metadata stored with the candidate.
7. Admin review rejects or approves for controlled export.
8. Supabase publication happens separately after the live bucket, metadata schema, and policies are verified.

## Security

- Production refuses to start without an Admin key or the shared compatibility key.
- Admin credentials protect image collection, candidate review, and schema diagnostics; Vendor credentials protect CSV matching; Customer credentials can access catalogue search. Admin credentials can access all roles.
- Health check is public and reveals only process status.
- Supabase service-role key stays server-side.
- Uploaded filenames are never used as storage paths.
- ZIP inspection rejects absolute and parent traversal paths.
- Image files are decoded and re-encoded.
- Source URLs and rights evidence are retained.
- Never crawl sites or reuse images in breach of their terms or rights.

## API consumers

Remote app servers call the engine with `X-Rivo-Engine-Key`. Do not embed this key in a public mobile app or browser bundle. Mobile/browser clients should call a trusted backend that then calls this service.

## Master image confidentiality

Product search and match responses intentionally return product identity and confidence only, not the master image URL. Vendor-facing matching must not reveal shared master-image storage paths. Customer-facing image delivery should be implemented through a separately authorized signed-URL or image proxy path after Storage policies are confirmed.

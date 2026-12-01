# Rivo Application Integration Contract

This document defines how the existing Rivo applications should consume the engine. It is an API contract, not an implementation of changes in the application repositories.

## Credential scopes

| Caller | Credential | Allowed operations |
|---|---|---|
| Rivo Admin backend | RIVO_ENGINE_ADMIN_KEY | All roles, image collection/review, diagnostics, cache refresh |
| Vendor backend | RIVO_ENGINE_VENDOR_KEY | Product matching, batch matching, wholesaler CSV analysis |
| Customer backend | RIVO_ENGINE_CUSTOMER_KEY | Approved master-catalogue search |
| Legacy/shared backend | RIVO_ENGINE_API_KEY | Compatibility access to all roles; avoid when separate keys are configured |

Never place these keys in a browser bundle or mobile application. Browser/mobile clients should call a trusted backend or Supabase Edge Function, which then calls this service.

## Vendor Portal

Use:
- POST /api/v1/matches for one vendor/import product.
- POST /api/v1/matches/batch for up to 500 rows.
- POST /api/v1/imports/csv for a wholesaler CSV.

The engine returns a master product ID, match confidence, match type, reasons, and a decision:
- auto_link_candidate: exact barcode/SKU/name/alias match with sufficient confidence and no known brand/pack conflict.
- admin_review: possible match requiring human confirmation.
- no_confident_match (CSV response label: new_product_candidate): no sufficiently strong match.

The engine does not create vendor inventory, change stock, set vendor prices, or write product rows.

Matching responses intentionally omit master image URLs and storage paths. Vendor listings must retain their own vendor image behavior and link to the master product by ID only.

## Customer App

Use POST /api/v1/search with the Customer key. The engine returns approved master-product identities and match confidence.

The current response intentionally does not include image URLs. Customer image delivery must use a separate authorized signed-URL or image-proxy flow after the live Storage bucket and policies are confirmed. Do not copy private master-image paths into vendor product rows.

## Rivo Admin

Use the Admin key for:
- GET /api/v1/diagnostics
- POST /api/v1/cache/clear
- POST /api/v1/images/collect-url and /collect-urls
- POST /api/v1/images/candidates and /candidates/batch
- POST /api/v1/images/archives/inspect and /archives/import
- GET /api/v1/images/candidates
- POST /api/v1/images/candidates/{id}/suggest-match
- POST /api/v1/images/candidates/{id}/review

An image can be approved for controlled export only when its master product exists, the image file exists, the source is recorded, a permitted rights status is selected, and a rights evidence note is supplied.

Candidate approval first records verified usage rights and the selected master product in the local queue. The Rivo Admin Catalogue Management page then uploads the approved WebP to the existing `product-images` Storage bucket, inserts or updates `universal_product_images`, and updates the master product's primary image fields. It finally calls the review endpoint with `action=mark_published` so the queue records the completed publication.

## Data ownership

- Supabase remains the single source of truth for approved master products and aliases.
- The engine's SQLite database is only a temporary local image-candidate queue.
- Vendor inventory and vendor-owned images remain in the Vendor Portal's existing tables/storage.
- Do not create a second permanent product catalogue inside this service.

## Expected HTTP behavior

- 200: request completed.
- 201: image candidate created or imported.
- 401: key missing or invalid.
- 413: upload exceeds a configured size limit.
- 415: unsupported file type.
- 422: invalid input, URL policy, or image content.
- 502: upstream Supabase or remote image-source failure.
- 503: required configuration or role key is missing.

## Integration prerequisites still outstanding

1. Verify live Supabase table definitions and RLS policies.
2. Confirm/create the private master-image bucket and its policies.
3. Implement Supabase image publication and signed URL generation.
4. Deploy the engine to a persistent runtime and configure secrets.
5. Add trusted backend/Edge Function proxies in the relevant Rivo applications.
6. Run end-to-end tests across Admin, Vendor Portal, Customer App, and Supabase.

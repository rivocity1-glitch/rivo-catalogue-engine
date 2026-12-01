# Rivo Application Integration Contract

This document records the current integration design and implementation boundaries for the standalone Catalogue Engine.

## Credential scopes

| Caller | Engine credential | Allowed operations |
|---|---|---|
| Rivo Admin backend | RIVO_ENGINE_ADMIN_KEY | Image collection/review, candidate files, publication state, diagnostics, cache refresh |
| Vendor backend | RIVO_ENGINE_VENDOR_KEY | Product matching, batch matching, wholesaler CSV analysis |
| Customer backend | RIVO_ENGINE_CUSTOMER_KEY | Approved master-catalogue search |
| Legacy/shared backend | RIVO_ENGINE_API_KEY | Compatibility access; avoid when separate role keys are configured |

Engine keys and the Supabase service-role key must never be placed in a browser bundle or mobile app. Rivo clients call the `catalogue-engine-proxy` Supabase Edge Function, which authenticates the Supabase session, verifies the caller in the `vendors`, `customers`, or `admin_users` table (Admin actions require the `super_admin` role), and adds the Engine key server-side.

## Database migration prerequisite

Apply the following migrations in timestamp order from the Admin or Vendor Portal repository before rollout:

1. `20261201000000_vendor_master_image_isolation.sql` removes exact shared-master image URL copies from vendor listing image fields while preserving other vendor-owned URLs, removes the public SELECT policy on `universal_product_images`, adds restrictive customer/Admin-only read policies to both `universal_product_images` and `universal_products`, and blocks vendor accounts from querying master product/image URLs. It also defensively removes the legacy vendor-to-master image sync trigger.
2. `20261201001000_vendor_import_image_ownership.sql` updates the vendor import RPC so future imports write only vendor-supplied image URLs and never copy the master image URL into `products.image_url`.

The existing `product-images` Storage bucket is still public. Vendor accounts no longer receive master URLs through the gallery table or vendor listing image fields, but a person who already knows a public object URL can still retrieve the object. Strict object-level confidentiality requires a private bucket and customer-authorized signed-URL delivery.

## Vendor Portal

The Smart Import flow calls the Edge Function with action `vendor_match`, which forwards to `POST /api/v1/matches`. Batch and CSV endpoints are also available through the proxy.

The Engine returns a master product ID, confidence, match type, reasons, and a decision:
- `auto_link_candidate`: exact barcode, normalized name, or alias match with no known brand/pack conflict. SKU matching is available in the matcher only if the master product source later exposes a SKU field.
- `admin_review`: a possible match requiring human confirmation.
- `no_confident_match`: no sufficiently strong match.

The Vendor Portal currently retains its existing database resolver as a temporary fallback if the Engine proxy is unavailable. A low-confidence Engine result is not auto-linked.

The Engine does not create vendor inventory, change stock, set vendor prices, or write product rows. Matching responses intentionally omit master image URLs and storage paths. Vendor listings retain their own uploaded image behavior and link to the master product by ID only.

The manual Add/Edit Product flow continues to call the existing master-linking RPC, but it no longer copies a shared master image URL into `products.image_url` or reads master image URLs into the vendor form. Smart Import no longer runs a post-import step that copies shared master image URLs into vendor listings. The Admin Image Acquisition Queue includes a preview-first cleanup action that removes exact master-image URL copies from legacy vendor product rows while preserving other vendor-owned image URLs.

## Customer App

The Customer key is reserved for `POST /api/v1/search`. The Customer App's current `shared-product-images` branch already falls back to `universal_product_images` and then `universal_products.image_url` when a vendor listing has no vendor-owned image. This behavior exists in the store product list and product detail screen. Vendor-uploaded images remain the first choice; the shared master image fills only an empty vendor image field.

The current customer image fallback reads Supabase directly using the app's public client. Confirm the live RLS policies allow customer reads of approved master image metadata and the corresponding Storage objects, while preventing vendor sessions from reading master image metadata. Do not expose a service-role key or copy master image URLs into vendor product rows.

## Rivo Admin

The Admin app now includes an **Image Acquisition Queue** tab under Catalogue Management. It uses the authenticated Supabase Edge Function proxy for:
- Listing staged candidates and loading image previews.
- Suggesting master-product matches from candidate filenames.
- Recording usage-rights status and evidence.
- Approving or rejecting candidates.
- Marking candidates published after the Supabase write.
- Downloading an approved ZIP bundle when needed.

The Admin publishing flow uses the authenticated Admin session to upload the approved WebP to the existing `product-images` Storage bucket, insert or update `universal_product_images`, and update the selected `universal_products` record. It then calls the Engine review endpoint with `action=mark_published`.

An image cannot be approved unless its master product exists, its image file exists, its source is recorded, a permitted rights status is selected, and a rights evidence note is supplied.

The Engine also includes a standalone local review console at `/admin`. For normal Rivo app usage, use the Admin app's proxy-backed Catalogue Management page rather than exposing Engine API keys in the browser.

## Data ownership

- Supabase remains the single source of truth for approved master products and aliases.
- The Engine's SQLite database is a temporary image-candidate staging queue, not a second product catalogue.
- Vendor inventory and vendor-owned images remain in the Vendor Portal's existing tables and Storage paths.
- Master image publication is performed by the authenticated Admin app using the existing Storage bucket and master-image metadata tables.

## Expected HTTP behavior

- 200: request completed.
- 201: image candidate created or imported.
- 401: Engine key missing or invalid.
- 403: Supabase caller does not have the required application role.
- 413: upload exceeds a configured size limit.
- 415: unsupported file type.
- 422: invalid input, URL policy, image content, or missing rights evidence.
- 502: upstream Supabase or remote image-source failure.
- 503: required configuration or role key is missing.

## Remaining integration prerequisites

1. Verify the live Supabase table definitions, Storage bucket visibility, and RLS policies against the existing app code.
2. Deploy the Engine to a persistent runtime and configure its role keys.
3. Set the Supabase Edge Function secrets and deploy `catalogue-engine-proxy`.
4. Verify Customer App master-image fallback and the customer/vendor RLS boundaries on the live Supabase project.
5. Run end-to-end tests across Admin, Vendor Portal, Customer App, and Supabase.

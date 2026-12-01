# Supabase Image Access and RLS Review

This is a deployment checklist, not an applied migration. The repository does not contain proof of the live Supabase policies or bucket configuration.

## Current app behavior

- The Admin app publishes approved master images to the existing `product-images` bucket and stores public URLs in `universal_products.image_url` and `universal_product_images.image_url`.
- The Customer App store listing and product detail screens use a vendor-owned `products.image_url` first, then fall back to the linked master product's image gallery or primary image.
- Vendor Portal Add/Edit and Smart Import no longer copy master image URLs into vendor product rows. Admin provides a preview-first cleanup action for legacy copies.

## Important public-bucket limitation

The current Customer App uses direct image URLs returned by Supabase Storage. This requires the configured master image bucket to be public. A public bucket means anyone who obtains an object URL can read that image; hiding the URL from Vendor Portal screens is not the same as private object access.

The Engine diagnostics endpoint checks whether the configured bucket exists and is public. It does not inspect or prove RLS policy correctness.

If Rivo requires strict master-image confidentiality from vendors and other unauthenticated viewers, the next architecture step is a private master-image bucket plus short-lived signed URLs delivered through an authenticated Customer/Admin proxy. That change must be implemented in the Customer App before making the bucket private.

## Inspect the live project before changing policies

Run these read-only queries in the Supabase SQL Editor:

```sql
select
  tablename,
  policyname,
  roles,
  cmd,
  qual,
  with_check
from pg_policies
where schemaname = 'public'
  and tablename in (
    'products',
    'universal_products',
    'universal_product_aliases',
    'universal_product_images'
  )
order by tablename, policyname;

select id, name, public, file_size_limit, allowed_mime_types
from storage.buckets
where id = 'product-images';

select
  grantee,
  table_name,
  privilege_type
from information_schema.role_table_grants
where table_schema = 'public'
  and table_name in (
    'products',
    'universal_products',
    'universal_product_aliases',
    'universal_product_images'
  )
order by table_name, grantee, privilege_type;
```

## Required access behavior

| Actor | Master product metadata | Master image metadata | Master image objects | Vendor product rows |
|---|---|---|---|---|
| Super Admin | Read/write | Read/write | Upload/read | Read/write |
| Customer | Read approved products | Read approved images | Read through current public URL behavior | Read active listings |
| Vendor | Only fields needed for product linking | No direct image gallery access | No master image browsing | Own rows only |
| Unauthenticated visitor | No table access | No table access | Public bucket URLs remain readable if bucket is public | No table access |

Do not blindly add a permissive policy: PostgreSQL permissive policies combine with OR semantics. Review and reconcile existing policies before adding or replacing any policy. In particular, verify whether any existing broad authenticated SELECT policy allows vendors to read `universal_product_images`.

## Deployment checks

1. Run Engine `GET /api/v1/diagnostics` using the Admin key.
2. Confirm all required columns exist in the three catalogue tables.
3. Confirm `product-images` exists and its public setting matches the chosen delivery design.
4. Inspect the RLS policies above using real vendor, customer and super-admin sessions.
5. Confirm the Admin image queue can publish a candidate and the Customer App can render the master fallback.
6. Confirm a Vendor session cannot query the master image gallery or see master image URLs in its product UI/network responses.

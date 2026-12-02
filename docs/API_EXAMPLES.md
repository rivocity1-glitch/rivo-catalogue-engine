# API Examples

Start the service locally with the PowerShell run script. Interactive API docs are available at http://127.0.0.1:8000/docs.

Send the matching role key as X-Rivo-Engine-Key: Admin for image collection/review and diagnostics, Vendor for CSV import and product matching, and Customer for catalogue search. The shared RIVO_ENGINE_API_KEY is a compatibility fallback.

## Check Supabase catalogue readiness

    $headers = @{ "X-Rivo-Engine-Key" = "YOUR_ADMIN_KEY" }
    Invoke-RestMethod -Method Get -Uri "http://127.0.0.1:8000/api/v1/diagnostics" -Headers $headers

The diagnostics endpoint performs read-only checks against the three catalogue tables. It does not modify data.

## Normalize a product name

    $headers = @{ "X-Rivo-Engine-Key" = "YOUR_CUSTOMER_KEY" }
    $body = @{ name = "Tata Salt 1 kg" } | ConvertTo-Json
    Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/v1/normalize" -Headers $headers -ContentType "application/json" -Body $body

## Match one product

    $headers = @{ "X-Rivo-Engine-Key" = "YOUR_VENDOR_KEY" }
    $body = @{
      name = "salt tata 1kg"
      brand = "Tata"
      barcode = "8901234567890"
      weight = "1 kg"
    } | ConvertTo-Json
    Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/v1/matches" -Headers $headers -ContentType "application/json" -Body $body

## Match a wholesaler CSV

    curl.exe -X POST "http://127.0.0.1:8000/api/v1/imports/csv" -H "X-Rivo-Engine-Key: YOUR_VENDOR_KEY" -F "file=@C:\path\to\wholesaler.csv"

The endpoint parses up to 1,000 rows and suggests master-product matches. It does not create products or vendor inventory.

## Collect an image from an approved URL

First add the exact image host to IMAGE_SOURCE_ALLOWED_HOSTS in .env and restart the service.

    curl.exe -X POST "http://127.0.0.1:8000/api/v1/images/collect-url" -H "X-Rivo-Engine-Key: YOUR_ADMIN_KEY" -F "url=https://images.example.com/product.webp" -F "source=approved manufacturer image host" -F "rights_status=unknown"

Only user-supplied HTTPS image URLs from allowlisted hosts are fetched. Redirects are rejected. The candidate remains pending until usage rights are verified and an Admin reviews it.

## Collect a batch of approved image URLs

    $headers = @{ "X-Rivo-Engine-Key" = "YOUR_ADMIN_KEY" }
    $body = @{
      source = "authorized manufacturer image feed"
      rights_status = "unknown"
      urls = @(
        "https://images.example.com/item-a.webp",
        "https://images.example.com/item-b.webp"
      )
    } | ConvertTo-Json
    Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/v1/images/collect-urls" -Headers $headers -ContentType "application/json" -Body $body

All hosts must be exact entries in IMAGE_SOURCE_ALLOWED_HOSTS. The collector rejects redirects and non-public DNS results. It downloads only the supplied image URLs; it does not crawl pages.

## Upload a single image candidate

    curl.exe -X POST "http://127.0.0.1:8000/api/v1/images/candidates" -H "X-Rivo-Engine-Key: YOUR_ADMIN_KEY" -F "file=@C:\path\to\product.png" -F "source=manufacturer catalogue" -F "rights_status=unknown"

## Import a ZIP image archive

    curl.exe -X POST "http://127.0.0.1:8000/api/v1/images/archives/import" -H "X-Rivo-Engine-Key: YOUR_ADMIN_KEY" -F "file=@C:\path\to\product-images.zip" -F "rights_status=unknown"

A ZIP import processes up to 100 images. For a 7z archive, extract it with 7-Zip and create a ZIP or upload the extracted images in batches of up to 100.

## List staged image candidates

    Invoke-RestMethod -Method Get -Uri "http://127.0.0.1:8000/api/v1/images/candidates?limit=100" -Headers $headers

## Image review

A candidate can be approved for controlled export only when:
- Its master product ID exists in Supabase.
- Usage rights are marked as licensed, permission granted, public domain, or an internal asset.

Approval requires a real master product ID, an existing candidate file, a recorded source, an allowed rights status, and a rights evidence note. This approval currently updates only the local staging queue. It does not publish to Supabase.


## Discover images for a master product (no paid search API)

The Engine looks up the master product in Supabase, reads its barcode, queries Open Food Facts by exact barcode and Wikimedia Commons by brand/product text, safely downloads available candidates, and stages them against that exact master product. Products without a barcode or products not found in Open Food Facts return a clear skipped/not-found result.

    $headers = @{ "X-Rivo-Engine-Key" = "YOUR_ADMIN_KEY" }
    $body = @{ product_id = "MASTER_PRODUCT_UUID"; limit = 6 } | ConvertTo-Json
    Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/v1/images/discover" -Headers $headers -ContentType "application/json" -Body $body

Bulk discovery accepts up to 100 master product IDs per request:

    $body = @{
      product_ids = @("MASTER_PRODUCT_ID_1", "MASTER_PRODUCT_ID_2")
      limit_per_product = 3
    } | ConvertTo-Json
    Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/v1/images/discover/batch" -Headers $headers -ContentType "application/json" -Body $body

Open Food Facts is primarily useful for packaged food/drink products with barcodes. Wikimedia Commons provides a free, licence-labelled fallback for broader product-name searches, but its catalogue is not comprehensive and may return irrelevant results. Images from both sources remain rights_status=unknown and pending until an Admin verifies exact product identity, image-specific licence and attribution requirements. Neither source guarantees coverage for every electronics, stationery, toy, or regional product.

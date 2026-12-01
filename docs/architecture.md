# Initial Architecture

## Runtime boundary

The Catalogue Engine is a server-side Python service. Client applications call its API; they do not import its Python modules or connect to its internal processing pipeline.

## Ownership

- **Rivo Supabase:** approved master products, aliases, approved image references, and existing catalogue relationships.
- **Catalogue Engine:** search orchestration, normalization, match scoring, image candidate ingestion, image validation, and processing jobs.
- **Rivo Admin:** human review and approval of product/image candidates.
- **Vendor Portal:** submits vendor product data for matching; it must not receive private master-image storage paths or service credentials.
- **Customer App:** searches approved catalogue data and displays images through the approved access path.

## Request flow

1. A client sends a request to the Catalogue Engine.
2. The engine validates and normalizes the input.
3. The engine queries the existing approved catalogue through a server-side adapter.
4. The engine returns candidates, confidence scores, and match explanations.
5. Admin approval is required for new catalogue products or image candidates.
6. Approved records are written to the existing Supabase catalogue according to its verified schema and policies.

## Security constraints

- Keep service-role credentials exclusively on the server.
- Authenticate and authorize application-to-service requests before exposing non-public catalogue operations.
- Do not trust vendor-submitted image URLs or file metadata.
- Validate file type, file size, and image content before processing.
- Preserve image source and usage-rights metadata.
- Do not expose private master-image URLs or storage paths to Vendor Portal.
- Do not implement database writes until existing Supabase tables, columns, RLS policies, and storage policies have been inspected.

## Planned API namespaces

- `/health` — process health.
- `/api/v1/search` — approved catalogue search.
- `/api/v1/matches` — product matching and confidence results.
- `/api/v1/imports` — image/product candidate imports.
- `/api/v1/review` — Admin review operations.

Only `/health` is implemented in the initial foundation.

# Deployment

## Local Docker

1. Copy `.env.example` to `.env`.
2. Set the Supabase URL, service-role key, role-specific Engine keys, image source allowlist, and master image bucket.
3. Start the service:

       docker compose up --build -d

4. Check:

       curl http://127.0.0.1:8000/health

The local SQLite candidate queue and staged WebP files persist under `./data/runtime` through the bind mount.

## Production requirements

- Use an always-on runtime with persistent storage mounted at `/app/data/runtime`. The SQLite queue and candidate image files must survive restarts and deployments.
- Put the service behind HTTPS. The Supabase Edge Function proxy refuses a non-HTTPS Engine URL.
- Do not expose Engine keys to client applications. Keep them in the Engine host environment and Supabase Edge Function secrets.
- Configure the Engine role keys independently.
- Configure `IMAGE_SOURCE_ALLOWED_HOSTS` with exact approved HTTPS hostnames only.
- Set `MASTER_IMAGE_BUCKET` to the bucket used by the Admin app.
- Use a backup policy for `data/runtime/candidates.sqlite3` and `data/runtime/images/`.
- Do not deploy with an ephemeral filesystem unless the candidate queue is migrated to durable Supabase storage/database tables.

## Supabase Edge Function

After the Engine has a stable HTTPS URL, configure the secrets documented in the Admin repository at `supabase/functions/catalogue-engine-proxy/README.md` and deploy that function from the Rivo Admin Supabase project.

## Health and diagnostics

- `GET /health` confirms the API process is alive.
- `GET /api/v1/diagnostics` (Admin key) checks the master catalogue table columns and configured Storage bucket.
- A ready schema check does not replace testing with actual vendor, customer, and super-admin sessions. Review [SUPABASE_SECURITY_REVIEW.md](SUPABASE_SECURITY_REVIEW.md).

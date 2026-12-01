# Windows + Cloudflare Tunnel deployment

This is the low-cost deployment path for the current Engine: run the FastAPI service on the Windows PC with persistent local image staging, and expose it through a Cloudflare Tunnel. The PC must remain powered on and connected to the internet. If the PC is off, Engine matching and image administration are unavailable.

## 1. Prepare the Engine

From the repository root:

```powershell
.\scripts\setup.ps1
Copy-Item .env.example .env
```

Edit `.env` and set:

- `APP_ENV=production`
- `APP_HOST=127.0.0.1`
- `APP_PORT=8000`
- `SUPABASE_URL` to the Rivo Supabase project URL
- `SUPABASE_SERVICE_ROLE_KEY` to the Supabase service-role key (server-side only)
- `RIVO_ENGINE_ADMIN_KEY`, `RIVO_ENGINE_VENDOR_KEY`, and `RIVO_ENGINE_CUSTOMER_KEY` to three different random secrets
- `IMAGE_SOURCE_ALLOWED_HOSTS` to exact approved image-host domains, separated by commas
- `LOCAL_DATA_DIR` to a persistent local folder with enough free disk space

Generate each Engine key separately from PowerShell using Python:

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

Never commit `.env`, send the service-role key in chat, or put Engine keys in `VITE_*` / `EXPO_PUBLIC_*` variables.

## 2. Start the Engine

```powershell
.\scripts\run-production.ps1
```

Check locally at `http://127.0.0.1:8000/health`. Keep this process running while setting up the tunnel.

## 3. Create the Cloudflare Tunnel

Install `cloudflared` on the Windows PC and authenticate it to the Cloudflare account that manages the Rivo domain:

```powershell
cloudflared tunnel login
cloudflared tunnel create rivo-catalogue-engine
```

Replace `catalogue-engine.example.com` everywhere below with a subdomain of the actual domain managed in your Cloudflare account. Create a tunnel configuration file at:

`%USERPROFILE%\.cloudflared\config.yml`

Use this structure, replacing the tunnel UUID and Windows username with the values created on that PC:

```yaml
tunnel: YOUR_TUNNEL_UUID
credentials-file: C:\Users\YOUR_WINDOWS_USER\.cloudflared\YOUR_TUNNEL_UUID.json

ingress:
  - hostname: catalogue-engine.example.com
    service: http://127.0.0.1:8000
  - service: http_status:404
```

Create the DNS route:

```powershell
cloudflared tunnel route dns rivo-catalogue-engine catalogue-engine.example.com
```

Run the tunnel:

```powershell
cloudflared tunnel run rivo-catalogue-engine
```

Verify that `https://catalogue-engine.example.com/health` responds before configuring the Edge Function. Do not expose the Engine's `/docs` or `/admin` routes publicly without the Admin API key; all protected API routes require their role-specific Engine key.

For unattended production use, configure both the Engine and cloudflared as Windows services and verify they restart after a reboot. The tunnel does not keep the PC awake or online.

## 4. Configure the Supabase Edge Function

In the Supabase project used by Rivo, set these Edge Function secrets:

- `RIVO_CATALOGUE_ENGINE_URL=https://catalogue-engine.example.com`
- `RIVO_ENGINE_ADMIN_KEY` = same value as the Engine's Admin key
- `RIVO_ENGINE_VENDOR_KEY` = same value as the Engine's Vendor key
- `RIVO_ENGINE_CUSTOMER_KEY` = same value as the Engine's Customer key
- `RIVO_ALLOWED_ORIGINS` = exact Admin and Vendor Portal origins, comma-separated

The standard Supabase function secrets `SUPABASE_URL`, `SUPABASE_ANON_KEY`, and `SUPABASE_SERVICE_ROLE_KEY` must also be present. Then deploy the `catalogue-engine-proxy` function from the Admin repository.

## 5. Apply the image ownership migrations

Apply these two SQL files once, in timestamp order, to the Rivo Supabase project:

1. `20261201000000_vendor_master_image_isolation.sql`
2. `20261201001000_vendor_import_image_ownership.sql`

The identical copies are present in both the Admin and Vendor Portal repositories. Do not run the same migration twice. These changes remove copied master URLs from vendor product rows, prevent future vendor imports from copying them, remove the legacy image-sync trigger, and restrict direct master catalogue/image metadata reads to authenticated customers and Admin users.

The existing `product-images` bucket is public. The database prevents vendor accounts from querying the master image URLs, but public objects remain retrievable by anyone who already knows the exact object URL. Private-object delivery is a separate future hardening task.

## 6. Final verification

After configuration, verify:

- `GET /health` through the public tunnel.
- Admin diagnostics report the required Supabase catalogue tables.
- Admin can stage, review, approve and publish an image with documented rights.
- Vendor Smart Import can match master products without receiving master image URLs.
- Customer App displays vendor-owned images first and approved master images as fallback.
- A vendor session cannot SELECT from `universal_products` or `universal_product_images`.

The Engine CI test and lint checks must pass before this deployment is treated as ready.

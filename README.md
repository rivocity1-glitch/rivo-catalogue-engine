# Rivo Catalogue Engine

A standalone catalogue intelligence service for RivoCity. It will provide shared product search, product-name normalization, alias matching, image candidate processing, and catalogue APIs for Rivo Admin, Vendor Portal, and Customer App.

## Current status

**Foundation phase.** This repository contains the initial FastAPI service skeleton and health-check endpoint. Product search, image collection, matching, and Supabase integration are not implemented yet.

## Architecture principles

- **Supabase remains the source of truth** for approved master products, aliases, and approved image metadata.
- This service owns processing and intelligence workflows; it must not create a second permanent product catalogue.
- Admin approval is required before an imported image or product candidate becomes part of the approved catalogue.
- Vendor-specific images remain separate from shared master-catalogue images.
- Never expose Supabase service-role credentials to client applications.
- Keep source URL, attribution, and usage-rights status with every imported image candidate. A publicly accessible image is not automatically licensed for reuse.

## Planned modules

| Module | Responsibility |
|---|---|
| Search | Search approved products by name, brand, barcode, and aliases |
| Normalization | Normalize spelling, units, pack sizes, and common naming variations |
| Matching | Score possible matches and return confidence/reasons |
| Image ingestion | Import image candidates from authorized files and sources |
| Image processing | Validate, resize, convert, and calculate image hashes |
| Review workflow | Submit candidates for Admin approval |
| Supabase adapter | Read/write the existing Rivo catalogue schema |

## Local setup

Requires Python 3.11 or newer.

```bash
python -m venv .venv
```

Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
```

Install the project:

```bash
python -m pip install --upgrade pip
pip install -e ".[dev]"
```

Create a local environment file:

```powershell
Copy-Item .env.example .env
```

Run the API:

```bash
uvicorn app.main:app --reload
```

OpenAPI documentation is available at http://127.0.0.1:8000/docs.

## Initial endpoint

- `GET /health` — confirms that the API process is running.

This endpoint does not yet verify Supabase connectivity.

## Tests

```bash
pytest
```

## Configuration

See [.env.example](.env.example). Do not commit real credentials or production secrets.

## Integration rule

Before implementing catalogue queries or database writes, inspect the actual Rivo Supabase schema and existing policies. Do not assume table columns, permissions, or storage bucket names.

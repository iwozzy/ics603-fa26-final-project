# Cloud Run single-container deployment

Deploy Lumiere to Google Cloud Run as one container, rebuilt and redeployed
automatically when `main` changes. Cloud Run terminates HTTPS, so Caddy is not
needed there; FastAPI serves both the API and the exported Expo site. This keeps
the deployment simple and cheaper (one container per instance). The Cloud Run
environment is an open beta: anyone can use it.

The existing two-container setup (backend + Caddy/web, Compose, E2E stack) stays
exactly as it is, for development, plain Linux/VM hosting, or scaling the two
parts separately.

## Goals

- A root `Dockerfile.production` that builds one self-contained Linux AMD64 image:
  the Python API plus the exported Expo SPA, no Caddy, no Node runtime.
- Cloud Run's console continuous deployment builds that Dockerfile from GitHub
  `main` through Cloud Build and deploys it.
- Behavior on Cloud Run matches the Compose deployment: same-origin API calls,
  origin checks, Secure guest cookie, per-IP and global caps.

## Non-goals (for now)

- Running migrations from Cloud Build. Migrations stay manual (`make migrate`)
  and are run before merging a schema change. A later `cloudbuild.yaml` design
  will add a migration step. Migrations never run on container start.
- Long-URL limits at Google's ingress. Revisit only if pasted-note searches fail.
- External load balancer, Cloud Armor, custom domain, new IP-resolution logic.

## Anti-goals

- Changing the Compose, Caddy, E2E, or existing per-service Dockerfile behavior.
- Exposing FastAPI's `/docs`, `/redoc`, `/openapi.json` publicly.
- Trusting arbitrary forwarded headers (`0.0.0.0/0`), which would let any
  client choose its quota IP.

## Approaches

1. **FastAPI serves the exported site in one container (chosen).** One image,
   one bill, one rollback unit; costs a small backend change and build steps
   duplicated from the two existing Dockerfiles.
2. Current two images as a Cloud Run multi-container service with Caddy as a
   sidecar. No code change, but both containers bill per instance, defeating
   the cost goal.
3. Static site on Cloud Storage/Firebase Hosting, API on Cloud Run. Cheapest
   static hosting, but two deploy targets and either cross-origin calls or
   rewrite setup, reopening cookie and origin-check concerns.

## Design

### Image

- `Dockerfile.production` at the repo root, built with the repo root as context.
  Stages mirror `frontend/Dockerfile` (Node 24 build, `npm ci`, `export:web`) and
  `backend/Dockerfile` (uv 0.13.7, Python 3.13 slim, frozen non-dev sync), with
  root-relative `COPY` paths. The runtime stage is the backend runtime plus the
  exported `dist` copied to `/app/static`, with `LUMIERE_STATIC_DIR=/app/static`.
- Same runtime user (10001), port 8000, and Uvicorn command and flags as the
  backend image (`--no-access-log`, `--no-proxy-headers`, h11 64 KiB limit).
- `Dockerfile.production.dockerignore`: deny by default, allow only the inputs
  the two existing per-service ignore files allow (frontend excludes tests and
  `src/test-utils/`). The root `.dockerignore` is left unchanged.
- Build steps are duplicated, not shared; a comment in each Dockerfile points at
  the others so version bumps stay in sync.

### Serving the site from FastAPI

- A new inbound HTTP adapter mounts the static directory at `/` after the API
  and health routes, only in `create_runtime_app()` and only when the static
  directory is configured. With it unset (Compose), the backend is unchanged.
- Real files are served as-is. Unmatched browser navigation (`GET`/`HEAD`, no
  file extension, outside `_expo/` and `assets/`) falls back to `index.html`.
- Never fall back for `/api/*` or `/health/*`: unknown API paths keep the API's
  existing error response. Missing JS/CSS/image files return 404.
- HTML responses get `Cache-Control: no-cache`; other files keep Starlette's
  default ETag/Last-Modified handling. (My call: no immutable caching for now.)
- Static requests make no database or provider calls and charge no usage.

### API docs

`create_runtime_app()` serves no `/docs`, `/redoc`, or `/openapi.json`.
`create_app()` and `make generate`'s OpenAPI export are unchanged. Under Compose
this changes nothing visible, since Caddy never forwarded those paths.

### Configuration

- Static directory: optional `LUMIERE_STATIC_DIR`, added to `Settings`
  (my call: follows the existing config pattern). Startup fails if it is set but
  has no `index.html`.
- `LUMIERE_TRUSTED_PROXY_CIDRS='["169.254.0.0/16"]'` on Cloud Run, the range
  Google's proxy is expected to connect from. No IP-resolution code changes.
  Verified on a private revision before going public (see Rollout).
- All other variables as in `compose.yaml`; secrets via Secret Manager.

### CI

Add a job that builds `Dockerfile.production` on pull requests, and add the new
Dockerfile and ignore file to the CI change filter, so a broken image fails
before merge. `main` is protected with required, up-to-date checks; Cloud Build
does not wait for GitHub Actions on its own.

## Rollout (operator steps, documented in the README)

1. Create the Cloud Run service via console continuous deployment: branch
   `^main$`, Dockerfile `/Dockerfile.production`, container port 8000,
   authentication required, env vars and secret references set.
2. Startup probe on `/health/ready`.
3. On the private revision, confirm the proxy peer is within
   `169.254.0.0/16`, the real client IP is the quota identity, a spoofed
   `X-Forwarded-For` is ignored, the guest cookie is Secure, and writes pass
   the origin check. If the peer is not stably in that range, stop and design
   the rightmost-entry fallback instead.
4. In Logging → Log Router, exclude this service's
   `run.googleapis.com/requests` logs from the default sink (URLs carry
   search text).
5. Run `make migrate` against the deployment database, then allow public access.

## Left to the builder

Exact adapter/module names, how docs are disabled in the runtime factory, test
layout (API tests against a temporary static directory covering `/`, nested
routes, assets, missing assets, API/health namespaces, `HEAD`, and docs paths),
and README wording.

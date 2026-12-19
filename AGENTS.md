# Repository Guidelines

## Security & Configuration

Do not read or write secrets. Never mention or commit secrets.

## App & Design Context

Lumiere is a guest-based movie discovery app: search for people or movies, follow
contributors, browse their movies on a timeline, and save/mark movies seen in a
watchlist. Movie search also accepts notes and photos via Pydantic AI; TMDB supplies
catalog data, and timeline storyline search uses pgvector embeddings.

- `README.md` covers setup, runtime constraints, and Cloud Run deployment.
- `docs/architecture/` describes feature behavior, request paths, and failure handling.
- `docs/superpowers/specs/` and `docs/superpowers/plans/` hold dated designs,
  amendments, and implementation plans. Check the relevant feature's later
  amendments when using an older design.
- `docs/samples/wireframes/` and `docs/samples/workflows/` contain UI references.

## Code Boundaries & API Changes

- Backend code lives in `backend/src/lumiere/`; frontend code in `frontend/src/`.
  Both use domain/application cores, inbound/outbound adapters, and bootstrap wiring.
  Backend core code cannot import Pydantic, FastAPI, SQLAlchemy, HTTPX, or Pydantic AI;
  frontend core code cannot import React/Expo or call `fetch`.
- Backend use cases own transactions through UnitOfWork ports. Do not hold a
  request-owned database transaction across provider I/O. Catalog and usage writes
  have separate background workers.
- Frontend screens/hooks live in `adapters/inbound/ui/`; HTTP repositories and
  transport mapping live in `adapters/outbound/api/`. Only the API adapter subtree
  imports generated transport definitions. `src/app/_layout.tsx` is the sole route
  allowed to import bootstrap wiring. Import-linter and ESLint enforce these rules.
- `ProfileStore` owns shared following/watchlist state and their mutation queues;
  `TimelineStore` owns timeline state. Reuse the stores wired in
  `frontend/src/bootstrap/container.ts` when changing actions across screens.
- After changing HTTP schemas/routes, run `make generate` and include both root
  `openapi.json` and `frontend/src/adapters/outbound/api/generated/` changes.
  Generation constructs inert services without runtime configuration; CI checks
  that both committed outputs match regeneration.

## Development & Verification

Python uses uv; `frontend/` and `e2e/` are independent npm packages with separate
lockfiles, not a root npm workspace. Run root Make targets from the repository root.

| Command | Scope / prerequisite |
| --- | --- |
| `make test` | Backend unit/API/mock-provider tests and frontend Jest; no containers or live services. |
| `make lint` | Ruff, Pyrefly, import-linter, frontend TypeScript and ESLint. **Runs Ruff formatting and can edit files.** |
| `make test-integration` | Real persistence/migration tests; starts and removes isolated Postgres with Docker. |
| `make test-e2e` | Playwright against the Docker backend/web/Caddy stack, disposable Postgres, and fixture providers. |
| `make test-cache-expiry` | Separate browser expiry check; uses a 10-second cache lifetime and waits 12 seconds. |
| `make test-evals` / `make lint-evals` | Optional evaluation tooling, separate from the normal test/typecheck targets. |

`backend/evals/README.md` documents live model evaluations; those dispatch paid
requests and are separate from offline verification.

## Runtime Constraints

- Run one backend process/replica: quota admission, guest validation caches, and
  work queues are process-local. Adding workers/replicas changes quota correctness.
- Migrations are explicit (`make migrate`), never run at startup. Application
  connections use the pooled database endpoint; migrations use the direct endpoint.
- `make dev` uses Compose/Caddy; Cloud Run uses `Dockerfile.production`, with
  FastAPI serving the exported Expo web app and API in one container.
- Search results use browser HTTP caching. Tab/sidebar visits retain mounted search
  state and allow pending searches to finish; reload resets it. Preserve this
  behavior when changing navigation or cancellation.
- Production diagnostics use sanitized spans. Access logging is deliberately off;
  queries, photos, model content, cookies, and SQL parameter values are excluded
  from runtime telemetry. Evals have a separate content policy.

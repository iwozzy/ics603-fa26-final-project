# Cloud Run Single-Container Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build one Cloud Run image in which FastAPI serves both the API and the exported Expo SPA, leaving the Compose/Caddy setup untouched.

**Architecture:** `create_app()` gains two keyword options: `static_dir` (mount the exported site after every route) and `expose_docs`. The runtime factory turns docs off and passes `LUMIERE_STATIC_DIR` from `Settings`. A root `Dockerfile.production` with its own ignore file builds the Expo export and the backend, then copies `dist` into the Python runtime image. CI builds that image on every pull request.

**Tech Stack:** FastAPI 0.162 / Starlette 1.10 (`StaticFiles`, `Mount`), pydantic-settings, uv 0.13.7, Python 3.13, Node 24, Docker BuildKit, GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-07-cloud-run-single-container-design.md`

## Global Constraints

- Do not change behavior of `compose.yaml`, `compose.test.yaml`, `deploy/caddy/*`, root `.dockerignore`, `e2e/`, or the build steps of `backend/Dockerfile` / `frontend/Dockerfile` (comments only).
- With `static_dir` unset and `expose_docs` left at its default, `create_app()` behaves exactly as today; `make generate`'s OpenAPI export output does not change.
- Runtime image: user `10001:10001`, port `8000`, command `uvicorn lumiere.main:create_runtime_app --factory --host 0.0.0.0 --port 8000 --no-access-log --no-proxy-headers --h11-max-incomplete-event-size 65536`; no Caddy, no Node.
- Build versions mirror the existing Dockerfiles: `node:24-slim`, `ghcr.io/astral-sh/uv:0.13.7`, `python:3.13-slim`.
- Static requests make no database or provider calls and charge no usage.
- No IP-resolution code changes. Cloud Run uses `LUMIERE_TRUSTED_PROXY_CIDRS='["169.254.0.0/16"]'` (documentation only).
- Migrations never run in the image or on startup.
- Backend checks stay green: `make test`, `make lint` (ruff, pyrefly strict, import-linter).

## Review Focus

1. **Wrong method or unknown path under `/api` or `/health`** (e.g. `PUT /api/v1/watchlist`, `GET /api/v1/nope`, `GET /health/nope`): the response matches today's (405 / JSON 404), never SPA HTML. Pinned in Task 1 (`test_api_namespaces_never_reach_frontend`).
2. **Path traversal through encoded dots** (`/%2e%2e/secret.txt`) never serves a file outside the static directory. Pinned in Task 1 (`test_traversal_is_not_served`).
3. **Reload or direct link to a nested route with a query string** (`/timeline?cursor=x`, `HEAD /following`) returns the SPA shell. Pinned in Task 1 (`test_navigation_falls_back_to_index`).
4. **Stale shell after a deploy:** every `index.html` response, including fallback and `304 Not Modified`, carries `Cache-Control: no-cache`. Pinned in Task 1 (`test_index_html_is_never_cached`).
5. **Docs paths with docs off:** `/docs` and `/redoc` get the SPA shell (not Swagger), `/openapi.json` is 404, and with no static dir all three are 404. Pinned in Task 1 (`test_docs_hidden`).

---

### Task 1: Serve the exported SPA from `create_app`

**Files:**
- Create: `backend/src/lumiere/adapters/inbound/http/frontend.py`
- Modify: `backend/src/lumiere/main.py` (`create_app` signature and body)
- Test: `backend/tests/api/test_frontend.py`

**Interfaces:**
- Produces: `mount_frontend(app: FastAPI, directory: Path) -> None` in `frontend.py`.
- Produces: `create_app(services: HttpServices, *, static_dir: Path | None = None, expose_docs: bool = True) -> FastAPI` in `main.py`.

- [ ] **Step 1: Write the failing tests** in `backend/tests/api/test_frontend.py`

Fixture `site(tmp_path) -> Path` writes `site/index.html` (`<!doctype html><title>Lumiere shell</title>`), `site/_expo/static/js/web/entry-abc123.js` (`console.log(1)`), `site/assets/logo.png` (any bytes), `site/favicon.ico`, plus `tmp_path/"secret.txt"` containing `outside`. Helper `client(app)` mirrors `tests/api/conftest.py`: `httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="https://app.test")`. Apps are built with `create_app(api.services, static_dir=site, expose_docs=False)` unless stated otherwise.

```python
async def test_root_and_files_are_served(api, site):
    # GET / -> 200, body contains "Lumiere shell"
    # GET /_expo/static/js/web/entry-abc123.js -> 200, body "console.log(1)"
    # GET /assets/logo.png and /favicon.ico -> 200

async def test_navigation_falls_back_to_index(api, site):
    # GET /following, /timeline?cursor=x, /watchlist/nested -> 200, "Lumiere shell" in text
    # HEAD /following -> 200

async def test_missing_assets_are_404(api, site):
    # GET /_expo/static/js/web/missing.js, /assets/missing.png, /missing.css -> 404
    # and "Lumiere shell" not in text for each

async def test_api_namespaces_never_reach_frontend(api, site):
    with_site = create_app(api.services, static_dir=site, expose_docs=False)
    without = create_app(api.services)
    for method, path in [("GET", "/api/v1/nope"), ("PUT", "/api/v1/watchlist"),
                         ("GET", "/api"), ("GET", "/health/nope")]:
        a = await client(with_site).request(method, path)
        b = await client(without).request(method, path)
        assert (a.status_code, a.text) == (b.status_code, b.text)
        assert "Lumiere shell" not in a.text
    # GET /health/live through with_site -> 200

async def test_traversal_is_not_served(api, site):
    # GET /%2e%2e/secret.txt -> 404 and "outside" not in text

async def test_index_html_is_never_cached(api, site):
    # GET /, /index.html, /following -> headers["cache-control"] == "no-cache"
    # repeat GET / with If-None-Match: <etag from first> -> 304 and cache-control == "no-cache"
    # GET /_expo/static/js/web/entry-abc123.js -> "no-cache" not in headers.get("cache-control", "")

async def test_docs_hidden(api, site):
    # with static: /docs and /redoc -> 200 with "Lumiere shell", "swagger" not in text.lower(); /openapi.json -> 404
    # create_app(api.services, expose_docs=False): /docs, /redoc, /openapi.json -> 404
    # create_app(api.services): /docs -> 200 with "swagger" in text.lower() (unchanged default)

async def test_without_static_dir_root_is_404(api):
    # create_app(api.services): GET / -> 404, GET /following -> 404
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv --directory backend run pytest tests/api/test_frontend.py -q`
Expected: FAIL with `TypeError: create_app() got an unexpected keyword argument 'static_dir'`

- [ ] **Step 3: Implement `frontend.py`**

- `class FrontendFiles(StaticFiles)` overrides `get_response(self, path: str, scope: Scope) -> Response`. On a 404 for a navigation path, serve `index.html`. A navigation path is one whose first segment is not `_expo` or `assets` and whose last segment has no suffix (`PurePosixPath(path).suffix == ""`). Any other error, or a 404 for a non-navigation path, is re-raised. Every response that serves `index.html` (direct, fallback, or 304) gets `Cache-Control: no-cache`. Construct it with `html=False`.
- `class FrontendMount(Mount)` overrides `matches(self, scope: Scope) -> tuple[Match, Scope]`. It returns `(Match.NONE, {})` when `scope["path"]` is `/api` or `/health` or starts with `/api/` or `/health/`, and otherwise defers to `super()`. This keeps the router's own 404/405 handling for those namespaces byte-for-byte unchanged.
- `mount_frontend(app, directory)` appends `FrontendMount("/", app=FrontendFiles(directory=directory, html=False), name="frontend")` to `app.router.routes`.

- [ ] **Step 4: Change `create_app`**

Add the keyword-only parameters. When `expose_docs` is false, pass `docs_url=None, redoc_url=None, openapi_url=None` to `FastAPI(...)`. Keep the existing `app.openapi()` customization unconditional. Call `mount_frontend(app, static_dir)` last, after the health routes, only when `static_dir is not None`.

- [ ] **Step 5: Run the tests**

Run: `uv --directory backend run pytest tests/api -q`
Expected: all pass, including the existing `test_openapi.py`.

- [ ] **Step 6: Lint**

Run: `make lint && git diff --exit-code -- openapi.json`
Expected: no errors; `openapi.json` unchanged.

- [ ] **Step 7: Commit**

```bash
git add backend/src/lumiere/adapters/inbound/http/frontend.py backend/src/lumiere/main.py backend/tests/api/test_frontend.py
git commit -m "feat(api): optionally serve the exported web app"
```

---

### Task 2: Runtime configuration: `LUMIERE_STATIC_DIR` and docs off

**Files:**
- Modify: `backend/src/lumiere/config.py` (add field and validator)
- Modify: `backend/src/lumiere/main.py` (`create_runtime_app`)
- Create: `backend/tests/unit/conftest.py` (move the `configured_environment` fixture and `LLM_CAPS` here from `test_config.py`; `test_config.py` imports `LLM_CAPS` from it)
- Test: `backend/tests/unit/test_config.py`, `backend/tests/unit/test_runtime_app.py`

**Interfaces:**
- Consumes: `create_app(services, *, static_dir, expose_docs)` from Task 1.
- Produces: `Settings.static_dir: Path | None = None` (env `LUMIERE_STATIC_DIR`).

- [ ] **Step 1: Write the failing tests**

```python
# test_config.py
@pytest.mark.usefixtures("configured_environment")
def test_static_dir_defaults_to_none():
    assert Settings().static_dir is None

@pytest.mark.usefixtures("configured_environment")
def test_static_dir_with_index(monkeypatch, tmp_path):
    (tmp_path / "index.html").write_text("x")
    monkeypatch.setenv("LUMIERE_STATIC_DIR", str(tmp_path))
    assert Settings().static_dir == tmp_path

@pytest.mark.usefixtures("configured_environment")
def test_static_dir_without_index_is_rejected(monkeypatch, tmp_path):
    monkeypatch.setenv("LUMIERE_STATIC_DIR", str(tmp_path))
    with pytest.raises(ValidationError):
        Settings()

# test_runtime_app.py
@pytest.mark.usefixtures("configured_environment")
def test_runtime_app_hides_docs_and_passes_static_dir(monkeypatch, tmp_path):
    # set LUMIERE_STATIC_DIR to tmp_path containing index.html
    # monkeypatch lumiere.bootstrap.build_container -> SimpleNamespace(services=sentinel)
    # monkeypatch lumiere.main.create_app -> records (services, kwargs), returns FastAPI()
    # create_runtime_app()
    # assert recorded services is sentinel and kwargs == {"static_dir": tmp_path, "expose_docs": False}
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv --directory backend run pytest tests/unit/test_config.py tests/unit/test_runtime_app.py -q`
Expected: FAIL (`Settings` has no attribute `static_dir`; recorded kwargs are empty).

- [ ] **Step 3: Implement**

Add `static_dir: Path | None = None` to `Settings`, with a `field_validator` that raises `ValueError("static directory must contain index.html")` when the value is set but `value / "index.html"` is not a file. The existing `create_runtime_app` try/except already turns that into `RuntimeError("runtime configuration is invalid")`. Change the call to `create_app(container.services, static_dir=settings.static_dir, expose_docs=False)`.

- [ ] **Step 4: Run all backend checks**

Run: `make test && make lint`
Expected: pass.

- [ ] **Step 5: Commit**

```bash
git add backend/src/lumiere/config.py backend/src/lumiere/main.py backend/tests/unit
git commit -m "feat(api): configure static web serving and hide docs at runtime"
```

---

### Task 3: `Dockerfile.production`, CI build, and README runbook

**Files:**
- Create: `Dockerfile.production`, `Dockerfile.production.dockerignore`
- Modify: `backend/Dockerfile`, `frontend/Dockerfile` (one sync comment each at the top)
- Modify: `.github/workflows/ci.yml` (change filter + new `production-image` job)
- Modify: `README.md` (new `## Cloud Run deployment` section after "Local setup")

**Interfaces:**
- Consumes: `LUMIERE_STATIC_DIR` from Task 2.

- [ ] **Step 1: Write `Dockerfile.production`**

Stages:
- `frontend-build`: same steps as `frontend/Dockerfile`'s build stage, with `COPY` sources prefixed by `frontend/`.
- `uv` and `backend-build`: same as `backend/Dockerfile`'s build stage, with sources prefixed by `backend/`.
- `runtime`: same as the backend runtime stage, plus `COPY --from=frontend-build /app/dist /app/static` and `ENV LUMIERE_STATIC_DIR=/app/static`. Same `USER`, `EXPOSE` and `CMD` as Global Constraints.

The first line comment says: "Mirrors backend/Dockerfile and frontend/Dockerfile; keep versions and steps in sync." Add the matching comment to each of those two files, naming `Dockerfile.production`.

- [ ] **Step 2: Write `Dockerfile.production.dockerignore`**

Deny by default (`*`), then allow `Dockerfile.production` and exactly the inputs the two per-service ignore files allow, root-prefixed. For each directory, re-exclude its contents before allowing selected files (`!frontend/`, `frontend/**`, `!frontend/package.json`, …). Then re-exclude `**/__pycache__`, `frontend/**/*.test.ts`, `frontend/**/*.test.tsx`, `frontend/src/test-utils/`, `**/.env*`, `**/node_modules`, `**/.venv`.

- [ ] **Step 3: Build and inspect the image**

Run: `docker build -f Dockerfile.production -t lumiere:production .`
Expected: success. The "transferring context" line is under a few MB, which means no `node_modules` or `.venv` were sent.

Run: `docker run --rm --entrypoint sh lumiere:production -c 'id -u; test -f /app/static/index.html && echo static-ok; command -v node || echo no-node; ls -a /app'`
Expected: `10001`, `static-ok`, `no-node`. `/app` holds `.venv src migrations scripts alembic.ini static pyproject.toml uv.lock .python-version` and no `.env`.

- [ ] **Step 4: Smoke-run against the disposable test database**

```bash
docker compose --env-file /dev/null -f compose.test.yaml up -d --wait postgres
LUMIERE_MIGRATION_DATABASE_URL=postgresql+psycopg://lumiere_test@127.0.0.1:15432/lumiere_test make migrate
docker run -d --name lumiere-smoke -p 127.0.0.1:18000:8000 --add-host=host.docker.internal:host-gateway \
  -e LUMIERE_DATABASE_URL=postgresql+psycopg://lumiere_test@host.docker.internal:15432/lumiere_test \
  -e LUMIERE_TRUSTED_PROXY_CIDRS='["169.254.0.0/16"]' \
  <the remaining synthetic values from compose.test.yaml's backend service> lumiere:production
```

Check with curl:

| Request | Expected |
|---|---|
| `/health/ready` | 200 |
| `/` and `/following` | 200 HTML containing `<div id="root">` |
| one real `/_expo/static/js/web/*.js` path taken from that HTML | 200 |
| `/docs` | SPA HTML, not Swagger |
| `/openapi.json` | 404 |
| `/api/v1/nope` | 404 JSON |

Then tear down: `docker rm -f lumiere-smoke` and `docker compose --env-file /dev/null -f compose.test.yaml down --volumes`.

- [ ] **Step 5: CI**

In the `changes` job's `shared` test, add `"Dockerfile.production"` and `"Dockerfile.production.dockerignore"` to the exact-path tuple. Add job `production-image`:

| Key | Value |
|---|---|
| `needs` | `changes` |
| `if` | `needs.changes.outputs.backend == 'true' \|\| needs.changes.outputs.frontend == 'true'` |
| `runs-on` | `ubuntu-latest` |
| steps | `actions/checkout@v7`, then `docker build -f Dockerfile.production -t lumiere:production .` |

Run: `python3 -c "import yaml,sys; yaml.safe_load(open('.github/workflows/ci.yml'))"` (or `uv run --with pyyaml ...`)
Expected: no error.

- [ ] **Step 6: README runbook**

Add `## Cloud Run deployment`, covering the spec's Rollout section as operator steps:
- console continuous deployment from `^main$` with `/Dockerfile.production`, container port 8000, authentication required at first
- environment variables as in `compose.yaml`, with secrets from Secret Manager, `LUMIERE_TRUSTED_PROXY_CIDRS='["169.254.0.0/16"]'`, and no `LUMIERE_SITE_ADDRESS`
- startup probe on `/health/ready`
- private verification: proxy peer, real client IP as the quota identity, spoofed `X-Forwarded-For` ignored, Secure cookie, writes pass the origin check; stop if the peer is outside the range
- Log Router exclusion on the `_Default` sink:
  ```text
  resource.type="cloud_run_revision"
  resource.labels.service_name="<service>"
  log_id("run.googleapis.com/requests")
  ```
- run `make migrate` manually before merging any schema change, then allow public access
- `main` protected with required, up-to-date checks, because Cloud Build does not wait for GitHub Actions

Say that the Compose/Caddy path is unchanged and that API docs are off in every runtime app.

- [ ] **Step 7: Commit**

```bash
git add Dockerfile.production Dockerfile.production.dockerignore backend/Dockerfile frontend/Dockerfile .github/workflows/ci.yml README.md
git commit -m "build: add Cloud Run single-container image"
```

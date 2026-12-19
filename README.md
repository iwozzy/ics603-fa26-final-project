# Lumiere

A web app that helps people discover movies from their favorite actors, directors and creative team. You can search for people, follow those whose work interests you, and browse their movies on a timeline. You can also search for movies using text or photos, find movies on the timeline by describing their storylines, and get movie suggestions.

The watchlist helps you keep track of movies you want to see and those you’ve already seen. The app works without creating an account.

Live app: https://ics603-fa26-final-project-889898446950.us-west1.run.app  

Recorded demo: [docs/demo.mp4](docs/demo.mp4) and [Google Drive](https://drive.google.com/file/d/1TwKtYaYbh5TGLAKePizNbL6G7fg_NTry/view?usp=share_link)  

<br>

Search for movies by title, or actors, directors, and creative contributors. Submit with Enter or the search icon; typing never sends a request. Cast & Crew returns up to seven valid people from the provider’s first page in provider order, with up to three movie/TV recognition titles. Movies returns up to seven provider-ordered title matches with optional year, thumbnail poster, and a one-line overview; no details, Add/Seen, or Watchlist actions. Both tabs retain independent state across tab/sidebar visits, allow pending completion while hidden, and reset on reload.

Movie-title model comparisons use separate [optional evaluation tooling](backend/evals/README.md), with offline tests and an explicit live baseline command.

## System overview

Cloud Run hosts one container: FastAPI serves the exported Expo/React web app and the API, and runs the Pydantic AI agents and background workers in the same process. Neon is the persistent Postgres database; pgvector stores movie overview embeddings in that same database. The Course Gateway provides model inference and embeddings.

```mermaid
flowchart TB
    Browser["Browser<br/>Expo / React web app<br/>Guest cookie and HTTP cache"]

    subgraph CloudRun["Google Cloud Run · one container / process"]
        API["FastAPI<br/>Static web app + API routes"]
        App["Application use cases<br/>Search, following, watchlist, timeline"]
        Agent["Pydantic AI agents<br/>Note / photo title extraction and suggestions"]
        Embedder["Pydantic AI embedder<br/>Storyline queries and movie overviews"]
        Memory[("In-memory stores<br/>Guest / query caches, quotas and work queues")]
        Workers["Background workers<br/>Usage, catalog, filmographies and embeddings"]
        API --> App
        App --> Agent
        App --> Embedder
        App <--> Memory
        App -.->|Queue work| Workers
        Workers --> Embedder
    end

    Neon[("Neon · Postgres + pgvector<br/>Guest profiles, following, watchlist, usage<br/>People, movies, credits and overview vectors")]
    TMDB["TMDB API<br/>People, movie metadata and credits"]
    Images["TMDB image CDN<br/>Posters and profile photos"]
    Gateway["Course Gateway<br/>LLM / vision models and embeddings"]
    Logfire["Logfire<br/>Optional telemetry"]

    Browser <-->|HTTPS: web assets and API requests| API
    Browser -->|Load images directly| Images
    App <-->|Read / write| Neon
    App <-->|Catalog lookups| TMDB
    Agent <-->|Model requests / results| Gateway
    Embedder <-->|Text / vectors| Gateway
    Workers <-->|Read / write| Neon
    Workers <-->|Filmography hydration| TMDB
    App -.->|Spans when enabled| Logfire
    Agent -.->|Model spans when enabled| Logfire
    Workers -.->|Worker spans when enabled| Logfire
```

The agents return titles to the application; the application resolves those titles against TMDB and owns database access. In-memory stores are local to the running process and reset on restart. Background catalog writes are best effort and do not delay search responses.

### Searching for movies using a photo

Adapted from [presentation slide 5: Photo import, end to end](docs/presentation/index.html#slide-5). This shows a successful search after guest bootstrap; the photo agent runs inside the FastAPI process.

```mermaid
sequenceDiagram
    participant Browser
    participant API as FastAPI / Cloud Run
    participant Gateway as Course Gateway
    participant TMDB
    participant DB as Neon DB

    Browser->>API: POST /api/v1/movies/search over HTTPS<br/>multipart/form-data, image attachment
    API->>API: Validate origin, guest and image<br/>Admit and charge model request
    API->>Gateway: Pydantic AI photo agent sends image bytes
    Gateway-->>API: Extracted movie titles
    Note over API,TMDB: Resolve the first seven titles concurrently<br/>Each lookup passes usage admission and provider gates
    API->>TMDB: Search movie titles
    TMDB-->>API: IDs, posters and movie metadata
    API->>API: Queue catalog persistence
    par Return search results
        API-->>Browser: Movie matches (Cache-Control: no-store)
        Browser->>Browser: Render matches with Add / Seen actions
    and Background catalog write
        API->>DB: Background writer upserts movie records
    end
    Note over Browser,DB: The photo is transient and is not stored by Lumiere.<br/>Saving a movie to the watchlist is a separate action.
```

The response does not wait for the background write, which may finish before or after the browser receives the matches. See [photo search architecture](docs/architecture/search-movies.md#photos) for upload limits and failure behavior.

## Local setup

Use Python 3.13+, uv 0.13.7+, Node 24+, npm, Docker Compose with named build contexts, and a running Docker engine. The three projects have independent lockfiles; there is no root npm workspace.

```sh
uv --directory backend sync --frozen
npm --prefix frontend ci
npm --prefix e2e ci
make test
make lint
make generate
git diff --exit-code -- openapi.json frontend/src/adapters/outbound/api/generated
```

`make test` needs no containers or external services. `make test-integration` starts and removes an isolated loopback Postgres 18 instance; it uses a fixed disposable test database, never the application connection. `make test-e2e` builds the real backend/web-Caddy stack with isolated Postgres and a fixture HTTP provider. `make test-cache-expiry` runs a separate browser check with a 10-second cache lifetime, confirms immediate reuse, then waits 12 real seconds to check expiry. Its test-only override does not change the normal browser suite's 300-second lifetime. These checks do not verify native releases, hosted deployment, or live provider behavior.

For application runtime, supply the variable names documented by the placeholder-only `.env.example` through your process environment. Application-owned names use the `LUMIERE_` prefix; unprefixed application names are no longer accepted. Tool-defined `OTEL_*`, `POSTGRES_*`, and `EXPO_*` names retain their standard spelling. Commands do not load an existing environment file. Set every positive request/daily/cumulative cap before live provider dispatch. Use a pooled `postgresql+psycopg://` application connection in `LUMIERE_DATABASE_URL` and a direct connection in `LUMIERE_MIGRATION_DATABASE_URL`. Run `make migrate` explicitly before starting the application. Startup does not migrate.

`make dev` builds and starts the backend plus one combined static-web/Caddy service at `http://localhost:8080`. Neon is the deployment database. For a local database, start `docker compose --env-file /dev/null --profile local-db up -d postgres`, then supply the appropriate local connection through the environment. Local database authentication is isolated to the development network and loopback port. Local profile data persists until the operator removes its volume.

Configure `LUMIERE_TRUSTED_PROXY_CIDRS` as a JSON array of only the actual ingress network CIDRs. Caddy sanitizes forwarded client metadata; the backend ignores forwarding headers from other peers. Keep `LUMIERE_IP_HASH_KEY` stable across restarts. Guest profiles and their opaque cookie credentials have no server expiry. Bootstrap sets an HttpOnly same-site cookie with a one-year `Max-Age` and renews its browser lifetime on every successful bootstrap, preserving the same cookie value and profile for a returning guest. Browsers can delete or limit cookies; losing the cookie creates a new guest identity without automatic recovery. The current request's normalized IP always supplies the quota context.

Validated guest identities are cached in memory per process, keyed by cookie digest and containing only profile identity. The cache has no TTL and defaults to a 10,000-entry LRU bound; hits update recency. Successful bootstrap warms the cache only after commit and transaction exit. Cache hits open no database transaction; misses, eviction and restarts use the authoritative database lookup. Bootstrap enforces an in-memory IP minute limit before accessing identity storage. Database credential deletion or mapping changes do not invalidate an already cached entry: it can remain accepted until eviction or restart, potentially indefinitely for an active guest. Warm validation and local search admission can survive a database outage until the accounting backlog fills. There is no shared invalidation or background cache refresh.

The supplied ingress listens on HTTP locally. For deployment, give Caddy a domain in `LUMIERE_SITE_ADDRESS` (Compose passes it to Caddy as `SITE_ADDRESS`) and expose its HTTPS/HTTP ports in your infrastructure, or put an HTTPS ingress in front. HTTP/2 terminates at ingress and falls back to HTTP/1.1 upstream. Hosting/publishing is an operator step outside this change.

## Cloud Run deployment

The root `Dockerfile.production` builds one image for Google Cloud Run. FastAPI serves both the API and the exported web app, so there is no Caddy and no Node runtime. Cloud Run terminates HTTPS. The image runs as user `10001` on port `8000` with the same Uvicorn command and flags as `backend/Dockerfile`. It sets `LUMIERE_STATIC_DIR=/app/static`, and startup fails if that directory has no `index.html`. Unknown browser paths outside `/api`, `/health`, `/_expo` and `/assets` that have no file extension get the app shell, served with `Cache-Control: no-cache`. A missing asset returns `404`. Unknown API and health paths keep their normal JSON errors. Static requests make no database or provider calls and charge no usage. API docs (`/docs`, `/redoc`, `/openapi.json`) are off in every runtime app; `make generate` still exports `openapi.json`. The Compose/Caddy path (`make dev`, `make test-e2e`, `backend/Dockerfile`, `frontend/Dockerfile`, the root `.dockerignore`) is unchanged. CI builds the production image on every pull request that touches the backend or frontend.

To build and run it locally: `docker build -f Dockerfile.production -t lumiere:production .`

Operator steps (one-time setup):

1. In the Cloud Run console, create the service with continuous deployment from GitHub: branch `^main$`, build type Dockerfile, source location `/Dockerfile.production`, container port `8000`, and **Require authentication** at first. Cloud Build produces a `linux/amd64` image.
2. Set the environment variables listed in `compose.yaml`'s `backend` service. These include `LUMIERE_AI_EMBEDDING_MODEL` (for example `text-embedding-3-small`), the gateway model that embeds timeline search queries and movie overviews. Put the database URL, TMDB token, IP hash key and AI gateway key in Secret Manager and reference them as secrets. Set `LUMIERE_TRUSTED_PROXY_CIDRS` to `["169.254.0.0/16"]`, the range Google's front end is expected to connect from. Enter every value without surrounding quotes: the console and Secret Manager keep quotes as part of the value. A quoted `LUMIERE_TRUSTED_PROXY_CIDRS` stops startup, a quoted `OTEL_EXPORTER_OTLP_HEADERS` (`Authorization=<token>`) sends no authorization header, and a quoted key such as `LUMIERE_IP_HASH_KEY` is accepted with the quotes as part of it. Do not set `LUMIERE_SITE_ADDRESS`, because there is no Caddy. The runtime does not need `LUMIERE_MIGRATION_DATABASE_URL`.
3. Set maximum instances to `1`. Quotas and the guest cache are per process; see "Run one backend process/replica" below.
   Choose instance-based billing ("CPU always allocated"). The backend keeps working after a response is sent: it hydrates filmographies after a follow, writes usage counts and stores people summaries. Request-based billing throttles the CPU between requests, so that work would stall until the next request arrives, and unflushed usage would be more likely to be lost when the instance scales to zero. Instance-based billing costs more per idle minute; minimum instances can stay at `0`.
4. Add a startup probe: HTTP `GET /health/ready` on port `8000`.
5. Verify on the private revision before anyone else can reach it:
   - the proxy peer the backend sees is inside `169.254.0.0/16`;
   - your real client IP is the quota identity;
   - a spoofed `X-Forwarded-For` sent by the client is ignored;
   - the guest cookie is `Secure`;
   - writes (follow, save) pass the origin check.

   If the peer is not stably inside that range, stop. Do not widen the CIDR (never `0.0.0.0/0`); IP resolution needs a new design first.
6. In Logging → Log Router, edit the `_Default` sink and add an exclusion filter so request URLs, which carry search text, are not stored:

   ```text
   resource.type="cloud_run_revision"
   resource.labels.service_name="<service>"
   log_id("run.googleapis.com/requests")
   ```

7. Run `make migrate` with `LUMIERE_MIGRATION_DATABASE_URL` pointing at the deployment database, then allow public (unauthenticated) access.

On every release:

- Protect `main` with required status checks that must be up to date before merging. Cloud Build deploys every push to `main` and does not wait for GitHub Actions.
- Migrations never run in the image or at startup. Run `make migrate` against the deployment database before merging any change that includes a schema migration.

## HTTP contract and storage

`POST /api/v1/guest-session` is retained as the compatible guest-identity bootstrap endpoint. It responds with an empty `200`, `Cache-Control: no-store`, and a persistent cookie on every success: new guests receive a fresh cookie, returning guests have the same cookie renewed with `Max-Age=31536000`. Cross-origin mutations are rejected. Search sends only the required `query` parameter to the provider; no hidden retry, next page, sorting, or deduplication is performed.

`GET /api/v1/people/search?query=...` trims the query and accepts 1–200 Unicode code points. A `200`, including an empty result, has `Cache-Control: private, max-age=<seconds>`, no cookie rotation, and no `Vary: Cookie`. Set `LUMIERE_SEARCH_CACHE_MAX_AGE_SECONDS` to a positive integer to configure the lifetime; the default is 300 seconds, and values above 10,000 seconds are supported. For example, `LUMIERE_SEARCH_CACHE_MAX_AGE_SECONDS=14400` permits four hours of browser caching. Every search failure returns an empty `500` with `Cache-Control: no-store`. The UI silently clears results on failure or empty success. Only the latest submission can update the screen; clearing or unmounting invalidates pending work.

Browser HTTP caching uses the normal transport policy. It may reuse the exact successful GET across guest-cookie changes. There is no application, server, or proxy search cache or service worker. Storage contains guest profiles/credential digests, usage counters, compact accounting retry checkpoints, and app-owned people summaries. Search responses retain `provider: "tmdb"` and safe-integer `provider_id`; `known_for_department` replaces `department`. Database person IDs and internal profile paths are excluded from responses.

Run one backend process/replica. Startup loads persisted daily and cumulative usage before serving searches. Before provider I/O, admission atomically checks and charges all nine global/guest/IP limits in memory and queues the six daily/total increments, with no accounting database call or wait in the request task. Guest counters use the durable profile ID; cookie renewal does not reset their budgets. Existing `LUMIERE_SESSION_*` configuration names still supply per-guest limits. Search and bootstrap minute limits are entirely local fixed UTC windows: they reset on restart, are never written to Postgres, and retain active counters rather than evicting them to admit more traffic. Each minute limiter holds at most 10,000 active keys and rejects new keys when full. Invalid searches and rejected admissions are uncharged; provider failure/cancellation retains an admitted charge.

Admission initialization has a separate 30-second timeout to allow cold database connections. It must load persisted counters before searches can be accepted; a timeout aborts startup. The admission service logs elapsed startup time at INFO on success and at WARNING on timeout, including the configured deadline on timeout. The runtime configures the `lumiere` logger to emit these messages to stderr without enabling dependency INFO logs. `startup_timeout` is a finite, positive constructor argument, with no new environment setting.

One background async task wakes after each charge and writes queued daily/total increments in batches of up to 64, returning database counts. Reconciliation adds remaining pending local charges to the confirmed counts, preserving requests admitted during a flush. A compact checkpoint per process run makes retries after uncertain commits idempotent, without per-search history. At most 1,024 searches may await persistence, including the active batch; a full backlog rejects new searches as storage unavailable. Writes have a five-second timeout and retry after one second. Shutdown stops admission and allows five seconds to drain before cancelling the writer and disposing connections. These are constructor defaults, with no new environment settings.

Flushed cumulative counts survive restarts and daily rollover. A crash or timed-out shutdown can lose unflushed charges; this is an accepted tradeoff. Multiple processes/replicas can overspend shared allowances, so they are unsupported for strict quota enforcement. New searches may continue during a database outage until the bounded backlog fills. Day keys are captured at admission so delayed writes retain their original date; historical minute rows are no longer used. No request-owned transaction spans provider I/O; the independent writer may persist while a provider request is running.

Stop application writers and run `make migrate` through `0005_async_usage` before starting this backend version with one process/replica. The migrations rename sessions to credentials, remove the former 24-hour expiry, aggregate mapped session counters by profile, and add accounting retry checkpoints. Existing profiles, cookie mappings and usage counters are preserved, including credentials past their former expiry. Drain and stop the new writer before downgrading 0005, which drops only checkpoints. Earlier admission functions remain for migration compatibility and are not used by the running application.

Migration `0004_counter_only_admission` drops `usage_reservations` and its existing per-attempt history, preserving all usage counters. There is no provider-outcome accounting; outcomes remain available in diagnostic telemetry. Downgrading 0004 recreates the former table empty and restores its admission function, but cannot recover dropped history. Downgrading 0003 restores the older per-session policy with fresh 24-hour expiry, assigning each profile's aggregate usage to one deterministic credential to preserve recorded totals. The HTTP response retains its seven-second deadline even while a dependency cleans up cancellation. Cancelled database units of work discard their connection so Postgres rolls back uncommitted changes without a network rollback acknowledgement.

## Architecture and diagnostics

The backend and frontend use domain → application → adapters → bootstrap dependency direction. Use cases own transaction boundaries through the UnitOfWork port. UI hooks own draft/loading/cancellation state. Only the API adapter subtree imports generated transport definitions. Root `openapi.json` is the contract; `make generate` exports it without runtime configuration and regenerates committed TypeScript/Zod definitions. The linters and mutation probes enforce the boundaries, including `_layout.tsx` as the sole route composition exception.

Telemetry is off by default and never authorizes usage. To enable it, set `LUMIERE_TELEMETRY_ENABLED=true` and supply `OTEL_EXPORTER_OTLP_ENDPOINT` and optional `OTEL_EXPORTER_OTLP_HEADERS` for your Logfire-compatible OTLP setup. Set `OTEL_RESOURCE_ATTRIBUTES` to `deployment.environment.name=local` for local development or `deployment.environment.name=prod` for production. This labels exported telemetry for filtering; the endpoint and authorization select the destination/project. Compose passes these standard `OTEL_*` settings to the backend, where the SDK reads them directly. Explicit Logfire spans record correlation, latency, selected/invalid counts, quota outcomes, and finite failure categories at HTTP, SQLAlchemy, and HTTPX boundaries. Database spans also record the executed SQL statement as `db.query.text`, retaining parameter placeholders without bound values. Use parameterized SQL so values stay out of statement text. Spans omit full request queries, payloads, raw exceptions, headers/cookies, connection strings, and SQL parameter values. FastAPI’s native telemetry is explicitly disabled so it cannot restore raw capture. No automatic framework/client instrumentation should be enabled over these exclusions. Export outages cannot block search.

When runtime telemetry is active, Pydantic AI also records native agent-run and model-request spans beneath `movies.search_note`, including model identity, timing, and token usage, and native `embeddings <model>` spans beneath `timeline.query_embedding` and `embeddings.pass`, with input count and token usage. Content, binary content, and serialized model-request parameters are disabled. Agent and model exceptions retain their type without messages or stack traces. Disabling telemetry or failing initialization clears native agent and embedder instrumentation. Evals retain their separate configuration.

Uvicorn access logging is disabled. Caddy access logging is off and its error-log filter removes request URIs and headers. Diagnose silent UI failures through `http.search`, `people.search`, `catalog.http`, `catalog.page`, and `database.query` spans and their status/category fields, never by turning on query-bearing access logs. `/health/live` and `/health/ready` make no provider calls; readiness checks the database only.

### Person persistence (2026-11-20)

Search offers only its selected nonempty batch of up to seven normalized summaries
to an in-memory best-effort queue and returns without waiting for storage. Response
order and duplicates are preserved. Persistence keeps the first occurrence of each
TMDB ID and sorts IDs for one atomic bulk upsert; repeat writes preserve app-owned
IDs and replace all summary fields, including clearing optional values. Migration
`0007_people` adds `people` with the approved UUID-derived 40-bit bigint default.

The adapter-owned pool registry assigns guest identity, accounting, readiness, following, watchlist and profile reads
to `application`, and people writes to `people_writer`. Each pool has five retained
connections plus five overflow, for at most twenty checkouts per backend process.
This isolates checkout capacity; both pools still share database resources.

The people dispatcher bounds queued plus in-flight work to 1,024 batches, with at
most ten incomplete batch tasks and fresh transactions for every attempt. Each
attempt times out after five seconds, retries at most three times with one-second
async delays, and retains its slot during retries. Full, stopped or unavailable
queues drop incoming batches without failing search. A five-second shutdown drain
runs alongside accounting cleanup; remaining work is cancelled and awaited before
both pools are disposed. Crashes, shutdown timeout and exhausted retries can lose
summaries. People writer health does not gate readiness or admission. Browser-cache
hits enqueue nothing. F002 follows require an existing stored person; a missing row returns an empty `500` and restores the client action.

Before stable V1, coordinated breaking contract changes are acceptable. Search URLs
contain only `query`; response compatibility and cache versioning are deferred.
After a breaking change, users may need to clear their browser cache and reload
the app to discard an old cached response. Revisit compatibility and cache
transition handling before publishing stable V1.

Sanitized `people.persistence` spans expose event kind, outstanding/in-flight
counts, attempt and integer duration milliseconds without person content. See the
[approved design](docs/superpowers/specs/2026-11-20-search-people-persistence-design.md).

### Following people (2026-11-23)

The persistent navigation reuses Search (`/`), Timeline (`/timeline`), Following (`/following`), and Watchlist (`/watchlist`) screens even when empty. Hover or focus a search row to reveal `Follow +`; touch reveals on the first completed tap and saves on the next visible-button tap. Outside touch dismisses the action without blocking controls. Keyboard actions have a focus border and support Enter/Space. `Following` in Search is status only. Following rows reveal `Unfollow` using the same styles, hover/focus, and two-tap touch interaction; Movies has a dedicated title-search tab whose rows offer `Add +`/`Seen?` (see below). Removing a row clears touch selection. Keyboard rollback restores the removed action only while focus remains on its list fallback. Leaving Search retains its query and results, and pending searches may finish while away. Clearing the input or unmounting still cancels search work, and reload starts Search fresh. Pending follows continue above navigation.

`GET /api/v1/following` returns `{"people":[],"limit":3}` for an empty profile; it is still served, but since F005 the client reads following through `GET /api/v1/profile`. `POST /api/v1/following` accepts only `{"provider":"tmdb","provider_id":4139}` and returns the full snapshot using search's six summary fields. `DELETE /api/v1/following` accepts the same identity-only JSON body and returns empty `204`, including an absent relationship or catalog person. All three operations have `Cache-Control: no-store`, empty `500` failures, and no provider usage. Bootstrap now also returns `X-Lumiere-Guest-Created: true|false`; a newly created guest clears obsolete client follows and queued work.

Migration `0008_follows` adds `follows` with guest/person foreign keys and a composite primary key. Async transactions use the `application` pool and commit before success. Follow locks the guest profile before membership/count checks. The named guest policy caps unique follows at three, including simultaneous requests; repeating a follow succeeds at the cap without changing its timestamp. Lists join current stored summaries in `followed_at DESC, person_id DESC` order. No person is created or updated by following or unfollowing. DELETE uses one parameterized `DELETE FROM follows USING people` to remove only the selected owned relationship, then awaits commit; it takes no profile lock and needs no migration. After guest identity resolution, an absent profile, person, or relationship succeeds with `204`; missing or invalid guest credentials still fail. Concurrent follow/unfollow requests across clients follow database visibility and row-lock timing, so an uncommitted follow may survive an overlapping unfollow. The shared client queue still preserves local click order.

The shared client store replays chronological follow/unfollow intents over confirmed state through one serial queue. Unfollow removes immediately and frees a slot; successful DELETE updates confirmed membership locally without parsing a body or issuing GET. Each settlement removes only its operation, preserving later intent, even for follow/unfollow/follow of the same person. Failure restores original membership/order; if a queued replacement temporarily pushes the projection above three, further additions stay hidden until it settles under the backend cap. Mutation failure rolls back optimism without an automatic retry or list read, even after an ambiguous commit; the user can retry manually. Reads (now one `GET /api/v1/profile`, held in the shared `ProfileStore`) occur at startup, Following entry, and new guest creation; Search entry and foreground changes do not refresh following. Failed refreshes retain confirmed rows. Initial Following loading, failure, and empty success leave its content blank without an activity indicator. Search responses remain independently browser-cacheable with following status overlaid locally.

Follow-time hydration, details/credits, timeline, authentication, and account prompts remain deferred. Sanitized `http.following.unfollow` and `following.unfollow` spans cover removal. See the [approved unfollow amendment](docs/superpowers/specs/2026-11-23-F002-unfollow-people-design.md), [following architecture](docs/architecture/follow-people.md) and the [approved F002 design](docs/superpowers/specs/2026-11-23-F002-follow-people-design.md).

### Movie title search (2026-11-30)

`GET /api/v1/movies/search` uses the existing guest/session bootstrap, provider client, private browser cache lifetime (default 300 seconds), and shared allowances under legacy `people_request`/`people_provider` counter names. Submit one title explicitly; typing/paste do not search. Missing optional metadata does not remove matches, duplicate IDs remain ordered, and empty/error states are blank. Movie search writes no catalog content; usage accounting continues. See [movie search architecture](docs/architecture/search-movies.md) for module boundaries and verification commands.

### Timeline storyline search (2026-12-09)

The Timeline screen has a storyline search field. `GET /api/v1/timeline?q=<text>` keeps only movies whose overview embedding has cosine similarity of at least 0.25 with the query's embedding, and otherwise pages exactly like the unfiltered timeline. A background worker embeds overviews of timeline-visible movies at startup and after each filmography hydration, on its own one-connection pool. Query vectors come from a 100-entry in-process cache in front of `LUMIERE_AI_EMBEDDING_MODEL` (required) on the AI gateway. Timeline cursors are now version 2 and scoped to the query, so v1 cursors from before this deploy are rejected once and the next refresh recovers. Local, test and e2e Postgres use the `pgvector/pgvector:pg18` image. Migration `0013_movie_embeddings` installs the `vector` extension and adds `movies.embedding`; run `make migrate` against Neon before deploying, as usual. See [timeline architecture](docs/architecture/timeline.md#storyline-search-f009) and the approved [F009 design](docs/superpowers/specs/2026-12-09-F009-timeline-semantic-search-design.md).

### Saving movies (2026-11-30)

Hover, focus, or touch a Movies search row to reveal `Add +` and `Seen?`, under the same reveal and two-tap touch rules as `Follow +`. `Add +` saves the movie (`Added`); `Seen?` saves it marked seen (`Added` + `Seen ✔`), even if it was not yet saved. Seen implies saved, and neither action can be undone. Guests can save at most ten movies. At the cap, unsaved rows offer no actions, while a saved, unseen movie still offers `Seen?`. Labels change optimistically. A failed save rolls back only what that press added, with no retry or reconciliation read. The Watchlist tab lists saved movies (undated first, then newest release first, then title) with the same row layout; its rows reveal `Remove` and a `Seen?`/`Seen ✔` toggle, both optimistic. Removing or un-seeing is only possible there, and the change shows in Movies search at once.

`POST /api/v1/watchlist` accepts exactly `{"provider":"tmdb","provider_id":122906,"seen":false}` and returns only `{"movies":[...],"limit":10}`. Each movie has the search candidate fields plus `seen`, ordered by `release_date` (undated first, then newest, then title). Movies search and watchlist movies return `release_date` (`YYYY-MM-DD` or `null`) in place of `release_year`. `DELETE /api/v1/watchlist` (`{"provider":"tmdb","provider_id":122906}`) and `PATCH /api/v1/watchlist` (the `POST` body) remove a movie or set its seen status; both return empty `204`, are idempotent no-ops when the row is absent, and `PATCH` never inserts. `GET /api/v1/profile` returns `{"following":{"people":[...],"limit":3},"watchlist":{"movies":[...],"limit":10}}` from one repeatable-read, read-only transaction. Both endpoints have `Cache-Control: no-store` and empty `500` failures, make no provider call, and charge no usage. Migration `0012_watchlist` adds `watchlist(profile_id, movie_id, saved_at, seen)`. A save locks the guest profile and upserts without ever clearing `seen` or moving `saved_at`. It rolls back an eleventh movie, and fails if Movies search has not yet stored the movie. The client's single `ProfileStore` keeps independent per-list queues and staleness guards for following and watchlist. See [save movies architecture](docs/architecture/save-movies.md), [watchlist architecture](docs/architecture/watchlist.md), and the approved [F005](docs/superpowers/specs/2026-11-30-F005-save-movies-design.md) and [F006](docs/superpowers/specs/2026-12-01-F006-watchlist-design.md) designs.

# F001 people-search architecture

Implemented architecture of `feature/brainstorming/F001-search-people` at
`d779554`, compared with `main` at `7a468ca`. This describes the code at that
snapshot, amended on 2026-11-20 for [asynchronous person persistence](../superpowers/specs/2026-11-20-search-people-persistence-design.md).

## Compact component diagram

```mermaid
flowchart TD
    UI["Expo / React UI"] --> HTTP["HTTP adapters + browser cache"]
    HTTP --> Caddy["Caddy"]
    Caddy --> API["FastAPI routes"]

    subgraph Backend["Single backend process"]
        API --> Guests["Guest identity + LRU cache"]
        API --> Search["SearchPeople use case"]
        Search --> Admission["In-memory quota admission"]
        Admission --> Queue["Bounded charge queue"]
        Queue -.-> Writer["Background usage writer"]
        Search --> Adapter["TMDB adapter"]
        Search --> PeopleQueue["Selected summaries: bounded queue"]
        PeopleQueue -.-> PeopleWriter["People dispatcher: up to ten batch tasks"]
    end

    Guests -->|"Bootstrap / cache miss"| AppPool["application pool: 5 + 5"]
    Writer -.-> AppPool
    AppPool --> DB[("PostgreSQL")]
    PeopleWriter -.-> PeoplePool["people_writer pool: 5 + 5"]
    PeoplePool --> DB
    DB -.->|"Startup usage snapshot"| Admission
    Adapter --> TMDB["TMDB API"]
```

## Detailed component overview

Arrows show runtime calls or data flow, rather than source-code imports. Dashed
arrows show background persistence, lifecycle work, or build-time generation.

```mermaid
flowchart TB
    subgraph browser["Browser — Expo / React Native Web"]
        UI["SearchPeopleScreen + useSearchPeople<br/>Submit, loading, cancellation, results"]
        FE["SearchPeople use case<br/>Normalize query"]
        HTTP["HTTP repository adapters<br/>Ensure guest identity, fetch, validate and map"]
        CACHE["Private HTTP response cache<br/>Configurable max-age; default 300 seconds"]
        UI --> FE --> HTTP
        HTTP --> CACHE
    end

    EDGE["Caddy<br/>Serves exported web app; proxies /api/* and /health/*"]
    CACHE -->|"Cache miss: same-origin HTTP"| EDGE
    EDGE --> API

    subgraph backend["FastAPI backend — one process / replica"]
        API["HTTP routers + failure boundary<br/>POST /api/v1/guest-session<br/>GET /api/v1/people/search<br/>7-second response deadline"]
        GUEST["GuestIdentityService<br/>Durable profile and cookie resolution"]
        LRU["GuestIdentityCache<br/>10,000-entry LRU; no TTL"]
        SEARCH["SearchPeople use case<br/>Normalize, admit and dispatch through the shared TMDB gate, select up to 7 people"]
        ADMIT["UsageAdmissionService<br/>In-memory minute, daily and total limits<br/>Global / guest / IP scopes"]
        QUEUE["Bounded in-process queue<br/>Up to 1,024 outstanding charges"]
        WRITER["One background async task<br/>Batches up to 64; retry with checkpoint"]
        UOW["UnitOfWork port → PostgreSQL adapter<br/>SQLAlchemy + psycopg"]
        CATALOG["PeopleCatalog port → TMDB adapter<br/>HTTPX + DTO validation and mapping"]

        API -->|"Resolve identity before search"| GUEST
        GUEST --> LRU
        GUEST -->|"Bootstrap or cache miss"| UOW
        API --> SEARCH
        SEARCH -->|"Charge before provider I/O"| ADMIT
        ADMIT --> QUEUE
        QUEUE -.-> WRITER
        WRITER -.->|"Flush daily / total charges"| UOW
        UOW -.->|"Startup snapshot and committed counts"| ADMIT
        SEARCH --> CATALOG
        SEARCH -->|"Offer selected immutable batch; no await"| PQ["People queue: 1,024 queued + in-flight"]
        PQ -.-> PW["Dispatcher: ten tasks; three attempts per batch"]
        PW -.-> PUOW["People UoW: atomic bulk upsert"]
    end

    DB[("PostgreSQL<br/>guest_profiles + guest_credentials<br/>usage_counters + usage_flush_checkpoints + people")]
    TMDB["TMDB API<br/>GET /3/search/person; first page"]
    UOW --> AP["application pool: 5 + 5"] --> DB
    PUOW --> PP["people_writer pool: 5 + 5"] --> DB
    CATALOG --> TMDB

    CONTRACT["Root openapi.json"]
    CONTRACT -.->|"Generate TypeScript + Zod transport definitions"| HTTP
```

The browser can satisfy a fresh cached search without reaching Caddy or the
backend. A successful backend response sets `Cache-Control: private` with the
configured lifetime, including for empty results. Bootstrap and error responses
use `no-store`. There is no backend search-result cache. Search URLs contain only
`query`. Before stable V1, coordinated breaking contract changes are accepted;
users may clear their browser cache and reload after a change. Response
compatibility and cache transition handling will be revisited before stable V1.

## Search request sequence

The sequence below assumes the browser needs a network response. The writer runs
independently and may flush while TMDB is still responding.

```mermaid
sequenceDiagram
    actor User
    participant Web as Browser UI + HTTP adapters
    participant API as Caddy / FastAPI
    participant Guest as GuestIdentityService + LRU
    participant Search as SearchPeople
    participant Usage as UsageAdmissionService
    participant Writer as Background writer
    participant DB as PostgreSQL
    participant TMDB as TMDB adapter / API

    Note over Usage,DB: At startup: load current UTC day and total counters before serving
    User->>Web: Submit a name
    Web->>Web: Normalize query#59; cancel superseded search
    opt Guest bootstrap needed by HTTP adapter
        Web->>API: POST /api/v1/guest-session
        API->>Guest: Bootstrap existing or new identity
        Guest->>Guest: Check per-IP bootstrap minute limit
        Guest->>DB: Find or create durable profile / credential#59; commit
        Guest->>Guest: Populate LRU after successful transaction
        API-->>Web: Set / renew HttpOnly cookie#59; no-store
    end
    Web->>API: GET /api/v1/people/search?query=...
    API->>Guest: Resolve cookie to profile + current IP key
    alt Valid identity in LRU
        Guest-->>API: GuestContext
    else LRU miss
        Guest->>DB: Look up credential digest
        DB-->>Guest: Stored identity, if valid
        Guest->>Guest: Cache valid identity
        Guest-->>API: GuestContext, or fail request
    end
    API->>Search: Execute normalized query with GuestContext
    Search->>Usage: Admit and charge
    Usage->>Usage: Check readiness and all caps#59; charge locally#59; enqueue
    Usage-->>Search: Admitted without database I/O
    par Provider request
        Search->>TMDB: Search first page
        TMDB-->>Search: Valid mapped people in provider order
        Search-->>API: Up to seven people
        API-->>Web: JSON + private cache header
        Web-->>User: Results, or blank state for empty result / failure
    and Asynchronous accounting
        Writer->>Usage: Consume queued charges in batches
        Writer->>DB: Add daily / total deltas + batch checkpoint#59; commit
        DB-->>Writer: Committed counter values
        Writer->>Usage: Reconcile confirmed counts#59; retain newer pending charges
    end
```

## Boundaries and operating constraints

- Both frontend and backend use ports and adapters. Application code imports
  domain types and defines ports; adapters implement those ports. The composition
  roots wire concrete adapters to use cases. React, FastAPI, HTTPX, SQLAlchemy and
  generated transport types stay outside the cores.
- The committed OpenAPI document is the frontend/backend contract. Generated
  TypeScript and Zod definitions are consumed only inside frontend API adapters.
- Guest credentials map to durable profile IDs. The cookie has a renewable
  365-day browser lifetime; server-side credentials have no expiry. Cached
  identities remain until LRU eviction or process restart.
- Search admission checks all nine global/guest/IP minute, daily and total caps
  in one event-loop turn. Daily and total usage equals confirmed database counts
  plus pending local charges. Minute counters stay in memory and reset on restart.
- Search passes the shared TMDB gate (`ProviderDispatch`, also used by movie
  search, note title searches and filmography hydration): at most 10 starts per
  rolling second and 10 in flight, one strict first-come line with no
  priorities, and a cooldown of at least 60 s (or `Retry-After`) after any TMDB
  `429`. The gate admits and charges only when the request starts, so a search
  that times out while waiting is not charged. See
  [movie search](search-movies.md#shared-controls-and-boundaries).
- Admission queues the charge before calling TMDB. Provider errors and cancelled
  searches retain that charge. No request-owned database transaction spans the
  provider call. A warm identity cache removes database reads from this path too.
- The writer retries the same writer ID and batch sequence after persistence
  failures. Counter updates and checkpoints commit together, making retries
  idempotent. A full backlog or unavailable writer rejects new admission.
- Strict quotas require one backend process/replica. A crash or a shutdown that
  exceeds the five-second drain can lose unflushed charges. The queue and minute
  limits are process-local.
- The browser adapter has an eight-second deadline; the HTTP response boundary
  has seven seconds; the TMDB adapter has five seconds. Bootstrap shares one
  in-flight operation across callers.
- Optional Logfire-compatible telemetry wraps services, HTTP and database
  boundaries. It is disabled by default and does not participate in quota
  decisions. Liveness and readiness routes make no TMDB calls; readiness checks
  writer capacity and database connectivity.

## Code map

| Responsibility | Source |
| --- | --- |
| Browser state and cancellation | [useSearchPeople.ts](../../frontend/src/adapters/inbound/ui/useSearchPeople.ts) |
| Frontend composition | [container.ts](../../frontend/src/bootstrap/container.ts) |
| API requests and guest bootstrap | [API adapters](../../frontend/src/adapters/outbound/api/) |
| Backend composition and lifecycle | [bootstrap.py](../../backend/src/lumiere/bootstrap.py) |
| HTTP endpoints and cache headers | [v1 routers](../../backend/src/lumiere/adapters/inbound/http/routers/v1/) |
| Search orchestration | [search_people.py](../../backend/src/lumiere/application/use_cases/search_people.py) |
| Durable identity and cache | [guest_identity.py](../../backend/src/lumiere/application/use_cases/guest_identity.py), [guest_cache.py](../../backend/src/lumiere/application/guest_cache.py) |
| Admission, queue and background writer | [usage_admission.py](../../backend/src/lumiere/application/use_cases/usage_admission.py) |
| Provider integration | [TMDB client](../../backend/src/lumiere/adapters/outbound/clients/tmdb_people/client.py) |
| Durable counters and batch checkpoints | [repositories.py](../../backend/src/lumiere/adapters/outbound/persistence/repositories.py), [models.py](../../backend/src/lumiere/adapters/outbound/persistence/models.py) |
| Same-origin serving and proxy | [Caddyfile](../../deploy/caddy/Caddyfile) |
| API contract | [openapi.json](../../openapi.json) |

## Person summary persistence amendment — 2026-11-20

The [approved design](../superpowers/specs/2026-11-20-search-people-persistence-design.md)
supersedes F001's identity-deferral and no-person-storage policy. Provider identity
is now retained end to end: `provider: "tmdb"`, positive safe-integer `provider_id`,
and `known_for_department` (frontend `knownForDepartment`). Internal normalized
profile paths are stored alongside the same zero-to-three recognition strings
served to clients. Search does not return the app-owned person ID.

```mermaid
sequenceDiagram
    participant Search
    participant Queue as People queue
    participant Writer as Independent batch task
    participant Pool as people_writer pool
    Search->>Queue: enqueue(selected[:7]) without awaiting
    Search-->>Search: Return response with original order/duplicates
    Queue-->>Writer: Dispatch when one of ten slots is free
    Writer->>Pool: Fresh UoW for each attempt
    Pool->>Pool: One sorted, deduplicated bulk upsert + commit
```

Each attempt has a five-second timeout including checkout and commit. Up to three
attempts use a one-second async delay, retaining their outstanding allowance and
slot. The 1,024-batch bound counts queued and in-flight work together. Saturation,
unavailability, exhausted retries, crashes and shutdown expiry may lose summaries;
search remains independent of those outcomes. Optional fields can be cleared by
updates, overlapping writes are last-applied, and existing app IDs remain stable.

Accounting and people drain concurrently for up to five seconds each; all remaining
work is cancelled and awaited before HTTP/pool disposal, including partial startup
failure. Client cancellation after enqueue leaves the independent write running.
Readiness still uses accounting health and the application pool. Two pools allow
at most twenty checked-out connections in total, without isolating server locks or
CPU. Future following must define how to handle missing people.

## F002 amendment — 2026-11-23

The [approved F002 design](../superpowers/specs/2026-11-23-F002-follow-people-design.md) and [implemented following architecture](follow-people.md) add persistent Search/Following navigation and profile-owned follows. The preceding diagrams describe the search path; a separate GET/POST `/api/v1/following` path uses the application pool and never dispatches the provider or enqueues people writes. It does not add profile flags to cached search responses. Current stored summaries and membership are read together; successful follow transactions lock the guest profile, enforce three, and await commit. A missing catalog row returns empty `500`, with optimistic rollback and manual retry only. Follow-time hydration is deferred.

The sidebar reuses Search, Timeline, and Following screens. Search retains its draft and results across sidebar visits, and pending searches may finish while away. Touch selection clears on departure; clearing the input or unmounting still cancels pending search, and reload starts Search fresh. Shared optimistic following survives navigation, overlays retained search results, and refreshes at startup, Following route entry, and new guest creation. Initial Following loading/error/empty has blank content. Bootstrap's creation header invalidates old-guest shared state; ordinary readiness revalidation preserves it. See the F002 architecture for mouse, keyboard, touch, ordering, and failure contracts.

## F004 amendment — 2026-11-30

The retained Search route now contains independent Cast & Crew and Movies panes, with accessible keyboard tabs and activity guards for hidden People row/focus behavior. Sidebar/tab visits preserve drafts/results and pending completions; reload defaults to Cast & Crew. Following's default row behavior remains active.

Movie search reuses the same guest/session bootstrap, HTTP client, configured browser-cache lifetime, admission instance and TMDB gate as People and hydration. Legacy `people_request`/`people_provider` keys measure their shared allowances. The separate movie use case never enqueues catalog writes. See [movie search architecture](search-movies.md) for the title-specific contract and implementation.

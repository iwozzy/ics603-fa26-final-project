# F011: timeline movie details modal

Date: 2026-12-11

Status: Approved by the project owner on 2026-12-11.

Wireframe: [F011-timeline-movie-details-modal.png](../../samples/wireframes/F011-timeline-movie-details-modal.png)

## Intent

A timeline row shows a movie but not why it is there or what the guest can do with it. Tapping or clicking a
row opens a dismissible modal floating over the timeline that shows the people behind the movie and lets the
guest add it to their watchlist or mark it seen. From the guest's point of view, the people they follow are
the reason a movie is on their timeline (watchlist movies excepted, which need no follow), so the FOLLOWING tab
answers "why is this here?". A thin strip coloured from the movie's own poster ties the modal visually to the
row it came from.

## Goals

- Tapping or clicking a timeline row opens the modal for that movie; clicking or pressing outside it dismisses it.
- A thin themed strip at the top: a 5-stop, 90 deg `linear-gradient` of colours sampled by Color Thief from the
  poster image the row has **already loaded**, without refetching it.
- Three tabs, FOLLOWING, CAST and CREW, each listing people from the movie's stored credits, each person shown
  with their avatar, name, and character (cast) or job (crew).
- Two actions, Add and Seen, that toggle the movie on the watchlist and its seen state. Neither dismisses the modal.
- The modal adapts to the screen but has a fixed size; a long list scrolls while the strip, the tabs and the
  actions stay put.
- A new `GET /api/v1/movies/{id}?include=credits` endpoint serves the modal from our database, visible only for
  movies on the guest's own timeline.
- Application-owned ids are used wherever the record already exists: `GET /api/v1/profile` returns `people.id`
  for followed people and `movies.id` for watchlist movies, and the watchlist endpoints accept a movie `id`.

## Non-goals

- **No movie-credits hydration.** The tabs show only credits already stored. Today `credits` is filled only by
  hydrating a followed person's filmography, so CAST and CREW usually show just the people some guest has
  followed, and a watchlist-only movie may show none. Hydrating a movie's full credits from TMDB is a separate,
  later feature (`movies.tmdb_last_credits_hydration` stays unused).
- No TMDB calls from the new endpoint.
- No URL, deep link or route for the modal; a reload closes it.
- No tapping a person inside the modal, and no follow/unfollow from it.
- No title, overview or poster repeated inside the modal (the wireframe has none; the row stays visible behind it).
- No themed strip colours on native iOS/Android in this feature; native shows the neutral fallback.
- No `followed_at` in the profile: `following.people` is already ordered by `followed_at DESC, person_id DESC`,
  and the client keeps that order.
- No Add or Seen buttons on watchlist-only movies (see Actions).

## Anti-goals

These would count as failure even if everything else worked:

- The endpoint lets a guest read a movie that is not on their own timeline. Follow and watchlist limits are what
  keep the catalogue from being exposed.
- The poster is downloaded again to sample its colours.
- The modal grows with its content, or the strip, tabs or actions scroll away with the list.
- An action closes the modal.

## Approaches

- **Selected: React Native `Modal`, opened from the timeline screen.** Tapping a row records the movie id and a
  handle to the row's loaded poster element in timeline-screen state and opens a transparent `Modal`. On web,
  react-native-web's `Modal` already supplies the portal, focus trap and Escape handling (`onRequestClose`). A
  full-screen pressable backdrop dismisses it. Details load on open through the app's usual port, use case and
  hook layering; the strip colours come from a platform-split module. Trade-off: no URL, so a reload closes it.
- **Rejected: a route-based modal (`/timeline/movie/[id]`).** It would give a URL and back-button dismissal, but
  it fights the `dangerouslySingular` screens and the timeline's retention and anchoring logic. A deep-linked
  open would also have no loaded poster to sample, which would force the refetch the owner ruled out.
- **Rejected: a hand-built overlay inside the timeline screen.** It would mean rebuilding the focus trap, Escape,
  scroll lock and `aria-modal` that `Modal` already provides, for no gain the wireframe needs.

## Behaviour

### Opening and dismissing

- The whole timeline row is pressable (`accessibilityRole="button"`, labelled with the movie title) and opens
  the modal on click, tap, Enter or Space. A scroll or drag on the timeline must not open it.
- The modal floats over a dimmed backdrop. Clicking or tapping the backdrop, pressing Escape or Android back
  dismisses it. Focus moves into the modal on open and returns to the originating row on close.
- Opening another movie means dismissing first; there is only ever one modal.

### Size and layout

- Fixed size from the window, not the content. *Builder's call on exact numbers*; a starting point is a width of
  `min(480, window width − 32)` and a height of `min(640, window height − 64)`, centred.
- Top to bottom: the themed strip (thin, about 8px, following the modal's rounded top corners), the tab bar, the
  scrollable person list (the only part that scrolls), and the action row (hidden for watchlist-only movies).

```
╭──────────────────────────────╮
│▓▓▓▓▓▓▓▓ poster gradient ▓▓▓▓▓│
│   FOLLOWING   CAST   CREW    │
│   ‾‾‾‾‾‾‾‾‾                  │
│  (◉)  Brad Pitt              │  ┐
│       Ladybug                │  │ scrolls
│  (◉)  David Leitch           │  │
│       Director               │  ┘
│        [ Add + ] [ Seen? ]   │
╰──────────────────────────────╯
```

### Themed strip

- Colours are sampled with Color Thief (`colorthief`, v3) as a 5-colour palette from the poster element the
  timeline row already rendered, and drawn as `linear-gradient(90deg, c1, c2, c3, c4, c5)` in palette order.
- **Web prerequisite:** a canvas can only read pixels from an image loaded in CORS mode. Today react-native-web's
  `Image` renders the poster as a CSS background plus a hidden `<img>` without `crossOrigin`, so sampling it would
  throw a security error. The web timeline poster therefore becomes a plain `<img crossOrigin="anonymous">`
  (`object-fit: cover`, same slot, size and failure fallback as today) through a web-only poster component.
  TMDB's image CDN sends `Access-Control-Allow-Origin: *`, so this loads exactly as before. The modal samples that
  element; nothing is fetched again. Risk to note: if the CDN ever stopped sending that header, web posters
  would fail to display at all, not just fail to sample.
- Fallback: no poster, a failed poster, a poster not yet loaded, a sampling error, or native → a neutral
  theme-coloured strip (`colors.surface` or similar, *builder's call*). Sampling must never break the modal.
- Sampling happens when the modal opens. Caching palettes per movie is *builder's call*.

### Tabs

- Labels FOLLOWING, CAST, CREW, rendered uppercase. Active-tab styling matches the Search screen's
  `SearchTabs` (underline on the selected tab, heading colour and weight, muted others), scaled down to fit
  the modal. Keyboard and ARIA behaviour mirrors `SearchTabs` (tablist, arrow keys, Home/End).
- The modal opens on FOLLOWING. An empty tab is blank: no message.
- **FOLLOWING:** credits whose person `id` is in `profile.following.people`, in that list's order (most recently
  followed first). Computed on the client; the endpoint does not mark follows.
- **CAST:** credits with `credit_type = 'cast'`, ordered by `credit_order` ascending (nulls last), regardless
  of follow status.
- **CREW:** credits with `credit_type = 'crew'`, in the order the endpoint returns them.
- **One row per person per tab** (Claude's proposal): when one person has several credits in the same tab (for
  example Director and Writer), they show once, with the roles joined by " · " in returned order. In FOLLOWING,
  a person's cast character comes before their crew jobs.
- **Row content:** avatar (`profile_image_url`, or the silhouette placeholder when null or failed, as in
  `PersonRow`), name, and below it `credit_character` for cast or `credit_job` for crew (omitted when null).

### Loading and errors

- The strip and tabs render immediately. While details load, the list area is blank: no spinner. If the request
  fails, the list area stays blank: no error message and no retry.
- When the action row appears is set out under Actions.

### Actions

- Add and Seen are hidden on a **watchlist-only** movie: one on the watchlist with no credit from a followed
  person. The client decides from what it already has, using the profile store (`following.people`,
  `watchlist.movies`, now carrying ids) and the credits:
  - **Not on the watchlist when the modal opens:** it can only be on the timeline through a followed person, so
    the action row shows **immediately**, without waiting for details. It stays for the life of that modal, even
    after Add puts the movie on the watchlist.
  - **On the watchlist when the modal opens:** the row is hidden until the credits load, then shown only if at
    least one credit belongs to a followed person. If the request fails, it stays hidden.
- State is read from the profile store's watchlist, matched by movie `id`:
  - Not on the watchlist: `Add +` saves unseen; `Seen?` saves as seen (seen implies added, as in search).
  - On the watchlist: `Added` removes it; `Seen?` / `Seen ✔` toggles seen.
- Writes go through the existing `ProfileStore` intent queue, so they are optimistic, serial and abandoned on a
  guest change, like the Search and Watchlist screens. Neither action dismisses the modal.
- When the watchlist is full (`canSave` false) and the movie is not on it, Add and Seen are not offered, as in
  movie search results.
- Removing a movie from the watchlist never takes a followed person's movie off the timeline, and watchlist-only
  movies have no actions, so no action can remove the movie behind an open modal.

## API

### `GET /api/v1/movies/{id}` (new)

- Same guest resolution as the other endpoints (session cookie via `services.guests.resolve`).
- `include` query parameter; `include=credits` adds `credits`. Without it the response has the movie fields only.
  An unknown `include` value, or a malformed or out-of-range `{id}`, is a validation failure. Following the app's
  convention (`validation_failure` in `errors.py`), it returns the same bare 500 with `no-store`, so the new path
  joins that mapping. Register the route so that `GET /api/v1/movies/search` still matches search and is never
  parsed as `{id}`.
- **Visibility:** the movie must be on the guest's timeline: the same predicate as the timeline's `_ELIGIBLE`
  (a release date and either a credit from a person this guest follows or a row in this guest's watchlist).
  Share the predicate rather than copying it.
- An unknown id, or one not visible to this guest, raises the domain failure that maps to the app's standard
  bare 500 (`Cache-Control: no-store`), identical in both cases so the response never reveals whether a movie exists.
- Success: `Cache-Control: private, max-age=300`.
- Response:

```json
{
  "id": 550,
  "title": "Bullet Train",
  "overview": "…",
  "poster_image_url": "https://image.tmdb.org/t/p/w500/…",
  "release_date": "2022-08-03",
  "credits": [
    {
      "id": 17,
      "name": "Brad Pitt",
      "profile_image_url": "https://image.tmdb.org/t/p/w180_and_h180_face/…",
      "credit_type": "cast",
      "credit_character": "Ladybug",
      "credit_order": 0,
      "credit_department": "Acting",
      "credit_job": null
    }
  ]
}
```

- Movie fields and poster URL size match `MovieSummaryResponse` from the timeline (`w500`).
- Credit fields map `people.id → id`, `people.name → name`, `people.tmdb_profile_path → profile_image_url`
  (built exactly as in `/api/v1/profile`: `w180_and_h180_face`), and the `credits.credit_*` columns by name.
- Ordering: `credit_type`, then `credit_order` (nulls last), then `credits.id`. This gives cast in billing order
  and crew in stable stored order.
- Known staleness: the 5-minute private cache can briefly omit a credit stored after the response was cached (for
  example right after following someone in the movie). This is accepted.

### `GET /api/v1/profile` (changed)

- `following.people[]` gains `id` (`people.id`). The person schema used for search results is unchanged, so
  followed people get their own response schema (the search shape plus `id`). `FollowingResponse` is also the
  response of `GET /api/v1/following` and `POST /api/v1/following`, so those gain `id` too.
- `watchlist.movies[]` gains `id` (`movies.id`). `WatchlistResponse` is also returned by `POST /api/v1/watchlist`.

### Watchlist writes (changed)

Each body is one of two shapes: the existing TMDB identity, or the application id. Search and the Watchlist
screen keep sending the TMDB form, and the modal sends the id form.

| Endpoint | TMDB form (unchanged) | Id form (new) |
|---|---|---|
| `PATCH /api/v1/watchlist` | `{provider, provider_id, seen}` | `{id, seen}` |
| `POST /api/v1/watchlist` | `{provider, provider_id, seen}` | `{id, seen}` |
| `DELETE /api/v1/watchlist` | `{provider, provider_id}` | `{id}` |

- The owner approved all three id forms. The modal's Add, remove and seen toggle use them.
- **Timeline-only guard on `POST` by id:** it may only save a movie visible on the guest's timeline (the same
  predicate as the details endpoint), otherwise the standard 500. `POST` returns the full watchlist with each
  movie's title, overview and poster, and movie ids are sequential. Without the guard, a save, read, remove loop
  over ids would expose the whole stored catalogue, the exposure the details endpoint's visibility rule
  prevents. The modal only offers Add on followed-person movies, so legitimate saves always pass. `PATCH` and
  `DELETE` by id touch only the guest's own watchlist rows and return nothing, so they need no guard.
- Saving by id still triggers the F010 overview-embedding `on_committed` callback.
- `openapi.json` and the generated client (`npm run generate:api`) are regenerated.

## Frontend shape

- **Domain:** a `MovieDetails` type (movie fields plus `credits: MovieCredit[]`). Followed people and watchlist
  movies gain `id: number`. Pending optimistic watchlist entries created from search have no id until
  confirmed. Id matching only considers entries that have one (*builder's call on typing*).
- **Port/adapter/use case/hook:** `MovieDetailsRepository` (port), an API adapter plus mapper and tests
  alongside the existing repositories, a `GetMovieDetails` use case, and a hook that fetches on open and aborts
  on close or guest change. Rely on the HTTP cache for repeat opens.
- **Profile store:** watchlist intents accept an id-identified movie for save, remove and set-seen, routed to
  the id forms of the endpoints. The existing TMDB-identified paths are unchanged. Saves from the modal stay
  optimistic. The optimistic entry is built from the details response (title, overview, poster, release date,
  `id`) and carries no TMDB identity. So the store must match and de-duplicate watchlist entries by either
  identity: `id` when both entries have one, otherwise `provider:providerId`. A pending entry the Watchlist
  screen cannot yet address by TMDB form offers no actions until confirmed (the confirmed entry carries both
  identities). This follows the owner's rule: application-owned records are addressed by application id, and
  TMDB ids are used only where the record may not be stored yet (search). Do not add TMDB identity to the
  timeline or details responses to work around this.
- **Pure tab derivation** (FOLLOWING intersection and order, CAST sort, per-person grouping, watchlist-only
  check) lives in a small, separately unit-tested module, not in the component.
- **Poster palette:** `poster-palette.web.ts` (Color Thief on the given `HTMLImageElement`, returning 5 CSS
  colours or null) and `poster-palette.ts` (native, returns null). Same split for the web `<img>` poster.
- **Components:** the modal, its tab bar, and a credit row (reusing `PersonRow`'s avatar and silhouette where
  practical). `TimelineList` makes rows pressable and passes the poster element up. `TimelineScreen` owns the
  open/closed state.
- New dependency: `colorthief` (^3.5, ships its own types and a browser build).

## Verification (builder's call on detail)

- **Backend integration (disposable PostgreSQL):** details are returned for a followed-credit movie and for a
  watchlist-only movie. Another guest's watchlist movie, a movie only another guest's follows reach, an undated
  movie and an unknown id all return the same 500. Credit fields, profile image URLs and ordering are correct.
  `include` omitted gives no credits. The `Cache-Control` headers are right. The profile, following and
  watchlist responses carry `id`. `POST`/`PATCH`/`DELETE` id forms work, and `POST` by id refuses an
  ineligible movie.
- **Frontend unit:** tab derivation (FOLLOWING follows profile order, excludes unfollowed, groups multi-role
  people; CAST billing order; CREW returned order). Watchlist-only detection. Palette fallback paths. Modal:
  opens from a row, backdrop and Escape dismiss, actions do not dismiss. The action row shows at once for an
  unsaved movie and survives Add. For a saved movie it waits for credits and stays hidden if the movie is
  watchlist-only or the request fails. Loading, failure and empty tabs are blank. The list scrolls while the
  strip, tabs and actions stay fixed.
- **e2e poster stub:** the `image.tmdb.org` route in `e2e/support/timeline.ts` must send
  `Access-Control-Allow-Origin: *`, or the CORS-mode posters won't display in tests.
- **e2e (fixture provider):** follow a person, open Timeline, click one of their movies, see them under
  FOLLOWING with their character or job, switch to CAST, press Add and see `Added`, press outside, and the modal
  closes.

## Docs

Add `docs/architecture/movie-details.md`, and update `docs/architecture/watchlist.md` (id forms) and
`docs/architecture/follow-people.md` (profile `id`).

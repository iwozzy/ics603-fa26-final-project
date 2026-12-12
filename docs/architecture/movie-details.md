# F011 movie details modal architecture

Implemented from the [approved F011 design](../superpowers/specs/2026-12-11-F011-timeline-movie-details-modal-design.md), 2026-12-11. Pressing a Timeline row opens a modal over the timeline. It shows the people behind the movie in three tabs, FOLLOWING, CAST and CREW, and offers the watchlist actions. A thin strip at the top is coloured from the poster the row already loaded. The modal is read from our own database: it makes no TMDB call, and it shows only the credits that filmography hydration has already stored.

```mermaid
flowchart TD
    Row[Timeline row: Pressable button] --> Screen[TimelineScreen: open movie, poster element, guest generation]
    Screen --> Modal[MovieDetailsModal: strip, TabBar, scrolling list, actions]
    Modal --> Hook[useMovieDetails: fetch on open, abort on change or close]
    Modal --> Palette[poster-palette: extract-colors on the row's loaded img]
    Modal --> Store[ProfileStore: following, watchlist, id-addressed intents]
    Hook --> HTTP[HttpMovieDetailsRepository: GET /movies/id?include=credits]
    HTTP --> API[Guest resolution; validation; private cache header]
    API --> Core[GetMovieDetails use case]
    Core --> DB[(PostgreSQL: movies, credits, people, follows, watchlist)]
```

## `GET /api/v1/movies/{movie_id}` (operation `getMovieDetails`)

- `movie_id` is an integer in `1..2^53-1`. `include` is optional and accepts only `credits`. An out-of-range or malformed id, or any other `include` value, is a validation failure: the usual bare `500` with `Cache-Control: no-store`, and no `422` in OpenAPI. The route is registered after `/api/v1/movies/search`, so search is never parsed as an id.
- The guest is resolved from the session cookie, as on every guest endpoint. A request without a valid guest fails with the bare `500`.
- **Visibility.** A movie is returned only if it is on this guest's timeline. The predicate is `TIMELINE_ELIGIBLE` (`backend/src/lumiere/adapters/outbound/persistence/eligibility.py`), the same SQL fragment the timeline query uses: the movie has a release date, and either a credit from someone this guest follows or a row in this guest's watchlist. An unknown id and a movie that is not visible raise the same `MovieDetailsFailed("not_found")`, so both get an identical bare `500` that says nothing about whether the movie exists.
- **Success** is `200` with `Cache-Control: private, max-age=300`. The body has the timeline movie fields (`id`, `title`, `overview`, `poster_image_url` at `w500`, `release_date`). With `include=credits` it also has `credits`. Without it, the `credits` key is absent, not null.
- **Credits.** Each credit is `id` (`people.id`), `name`, `profile_image_url` (`w180_and_h180_face`, as in the profile), `credit_type`, `credit_character`, `credit_order`, `credit_department` and `credit_job`. They are ordered by `credit_type`, then `credit_order` (nulls last), then `credits.id`. That puts cast in billing order and crew in stored order. Filmography hydration writes credits in provider credit id order, so a person's crew jobs come out in that order.
- **Staleness.** The private five-minute browser cache can briefly miss a credit stored after the response was cached, for example right after following someone in the movie. This is accepted.
- **Layers.** The router calls `GetMovieDetails`. It rejects an invalid id without opening a unit of work. `PostgresMovieDetailsUnitOfWork` runs one movie query and, only when credits are asked for, one credits query, on the `application` pool. Storage errors become `MovieDetailsFailed`. Requests get the HTTP span `http.movies.details`, with `failure_category` `not_found` for a movie that isn't visible and `invalid_request` for a malformed request. There is no application-level span for the use case.

## Application ids in profile and watchlist responses

`GET /api/v1/profile`, `GET`/`POST /api/v1/following` and `POST /api/v1/watchlist` now carry application ids: `people.id` on followed people and `movies.id` on watchlist movies. Search results keep their TMDB-only shape. The client uses these ids to find the followed people among a movie's credits and to address the modal's watchlist writes by id. See the F011 amendments in [follow-people.md](follow-people.md) and [watchlist.md](watchlist.md).

## Client

**Opening and dismissing.** `TimelineList` wraps each row in a `Pressable` (`accessibilityRole="button"`, labelled with the title), so click, tap, Enter and Space all open it. Rows keep the default cursor instead of react-native-web's pointing hand. It also collects each row's poster element through `posterRef`. `TimelineScreen` stores the open movie, its poster element and the guest generation. The modal renders only while that generation is still current, so a guest change closes it. It is a transparent React Native `Modal` with `animationType="fade"`. A full-window backdrop `Pressable` ("Close movie details"), dimming the timeline with 20% black, dismisses it, and so does `onRequestClose` (Escape on web, back on Android). On web, react-native-web traps focus inside the modal and returns it to the row on close. It handles Escape only once the 300 ms fade-in has finished, so an Escape pressed during the fade-in does nothing. No action inside the modal dismisses it.

**Layout.** The card is a fixed `min(480, width − 32)` × `min(498, height − 64)`, centred, with 16 px rounded corners clipping its contents. From top to bottom: the 48 px strip, a compact `TabBar`, a `ScrollView` list (the only part that scrolls), and the action row, with no divider above it. The 498 px height is derived in `MovieDetailsModal.tsx` so that the list shows 3.6 people before it scrolls (`VISIBLE_PEOPLE`, `CREDIT_ROW_HEIGHT`); the cut-off row hints that it scrolls.

**Loading.** `useMovieDetails(movieId)` fetches `GET /movies/{id}?include=credits` through the `GetMovieDetails` use case and `HttpMovieDetailsRepository`. It aborts on close, on a change of movie, and on unmount, and returns details only when they belong to the current movie. Repeat opens rely on the browser cache. While loading, after a failure, and on an empty tab the list is blank: no spinner, no message, no retry.

**Tabs.** `TabBar` is the generic tab bar shared with Search (`SearchTabs` wraps it). It has roving `tabIndex`, wrap-around arrow keys, Home and End, and a `compact` size for the modal (15 px uppercase). The derivation is pure and lives in `frontend/src/domain/movie-details.ts`:

- `followingPeople`: credits whose person id is in `profile.following.people`, in that list's order (most recently followed first).
- `castPeople`: cast credits in server (billing) order.
- `crewPeople`: crew credits in server order.

Each tab shows one row per person, with that person's roles joined by " · " (`CreditRow`, `PersonAvatar` at 64 px). In FOLLOWING, a person's cast characters come before their crew jobs. A null role is skipped.

**Actions.** `actionsVisible` hides the action row on a watchlist-only movie: one on the watchlist with no credit from a followed person.

- **Not saved when the modal opened.** The movie can only be on the timeline through a followed person, so the row shows at once and stays for the life of the modal, even after Add.
- **Saved when the modal opened.** The row waits for the credits and shows only if one of them belongs to a followed person. If the request fails, it stays hidden.
- **Recording "saved at open".** The modal records whether the movie was saved the first time the profile's watchlist is confirmed.
- **Full watchlist.** When the watchlist is full and the movie is not on it, no actions are offered.

Two buttons, both matched by `id` against the profile store's watchlist:

| Movie | Buttons | Writes |
|---|---|---|
| Not on the watchlist | `Add +`, `Seen?` | Save by id, unseen or seen |
| On the watchlist | `Added`, `Seen?` / `Seen ✔` | Remove by id, set seen by id |

The writes go through `ProfileStore`'s serial optimistic queue. An optimistic modal save carries the movie's id and its facts from the timeline row, and no TMDB identity.

## Themed strip and CORS posters

- **Sampling.** [extract-colors](https://github.com/Namide/extract-colors) (^4.2, `extractColorsFromImageData`) samples the poster with its defaults apart from a colour `distance` of 0.17 (default 0.22) and a `lightnessDistance` of 0.35 (default 0.2). The poster is drawn into a canvas at its natural size first: the library's own `extractColorsFromImage` draws an `<img>` at its displayed size, which crops it, and it rewrites the element's `crossOrigin`. It samples the `<img>` element the timeline row already loaded, once, when the modal opens. The poster is never fetched again.
- **Choosing colours** (`pickPosterColors` in `strip-style.ts`). Largest area first. Three or fewer colours are all kept. Otherwise colours under 1% of the image go, then the larger of the two largest left if darker than 26% HSL lightness (at most one is dropped), and at most the four largest stay.
- **Weighting** (`stripShares`, `posterGradient`). Each colour gets a share of the strip in proportion to area^0.7 (`WEIGHT_EXPONENT`), so larger colours get more but less than in proportion, and no share is under 1/n² for n colours (6.25% for four, 25% for two). Its gradient stop sits at the centre of its share, so neighbouring colours blend. A single colour is drawn flat.
- **Fade.** On web the strip's lower edge fades out through a CSS mask (`linear-gradient(to bottom, #000 80%, transparent)`), so it blends into the card in either theme.
- **Shared values.** `posterGradient` and `STRIP_HEIGHT` live in the platform-free `strip-style.ts`. A `.web` file must not import its own base name (`./poster-palette`, `./ThemedStrip`), because on web that resolves back to the `.web` file itself.
- **CORS requirement.** A canvas can read pixels only from an image loaded in CORS mode. So the web timeline poster (`TimelinePoster.web.tsx`) is a plain `<img crossOrigin="anonymous">` with `object-fit: cover` in the same slot, instead of react-native-web's `Image`. TMDB's image CDN sends `Access-Control-Allow-Origin: *` only to requests that carry an `Origin`, with no `Vary: Origin`, and lets browsers cache posters for a year. A copy of a poster cached by a non-CORS load (every timeline poster before F011, through react-native-web's `Image`) lacks the header, and a CORS load that reused it would fail to display. So the CORS poster requests the same URL with a `cors` query marker, giving it a browser cache entry of its own; the CDN ignores the query. If the CDN ever stopped sending the header, web posters would fail to display at all, not just fail to sample. The e2e poster stubs send the header for the same reason.
- **Fallback.** Several cases fall back to the neutral strip in the theme's surface colour: no poster, a poster not yet loaded or failed, a sampling error such as a tainted canvas, no colour left after choosing, and native (`poster-palette.ts` always returns null). Sampling never breaks the modal.

## Verification

- **Backend integration (disposable PostgreSQL).** Visibility for a followed-credit movie and for a watchlist-only movie. The same failure for another guest's movies, an undated movie and an unknown id. Credit mapping and order.
- **API tests.** Headers, validation, and the OpenAPI contract.
- **Frontend unit tests.** Tab derivation, action visibility, the palette fallbacks, the repository and hook, the modal, and opening it from the timeline.
- **End-to-end** (`e2e/tests/timeline-movie-details.spec.ts`). Open a followed person's movie, read FOLLOWING, CAST and CREW, then Add and Seen by id (checked against `GET /profile`), and dismiss with Escape and with the backdrop. A second test checks that the strip is a gradient of at least two colours from a stubbed five-colour PNG poster fetched once, and that a movie with no poster gets the neutral strip.

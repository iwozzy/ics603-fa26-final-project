# F010: watchlist movies in the timeline

Date: 2026-12-10

Status: Approved by the project owner on 2026-12-10.

## Intent

Today a guest's watchlist lives only on the Watchlist tab, and the Timeline shows only movies credited to
people the guest follows. The guest should see all their movies in one place: the Timeline combines movies
from people they follow with movies on their watchlist. Watchlist movies are seamlessly interleaved and
behave exactly like every other timeline movie.

## Goals

- The Timeline shows every dated movie that is credited to a followed person **or** is on the guest's
  watchlist, each exactly once.
- The backend returns the combined set, so paging in both directions, the anchored tab-return refresh and
  storyline search (`q`) all work over it unchanged.
- Watchlist movies, including ones saved from Movies search with nobody the guest follows in them, are
  found by storyline search.

## Non-goals and anti-goals

- No marker, badge or styling that distinguishes watchlist movies, and no seen indicator. A watchlist
  movie that is visibly different from its neighbours is a failure.
- No change to the HTTP contract, the response shape, the cursor format or version, or the frontend.
- No live update of an open timeline. As today, it reflects changes on route entry or reload.
- No new watchlist actions on the Timeline.

## Behaviour

- **Eligibility.** A movie is on a guest's timeline when it has a release date and either a followed
  person has a credit on it or the movie is in that guest's watchlist. A movie that qualifies both ways
  appears once.
- **Display rules unchanged.** Ordering by `(release_date DESC, id DESC)`, the initial page starting at
  UTC today, the five read modes, the `opposite_*` probes, page limits and `as_of` all stay as they are.
- **Undated watchlist movies stay off the timeline.** The watchlist allows a null `release_date`; the
  timeline's release-date rule still excludes them. They remain visible on the Watchlist tab.
- **Seen movies are shown.** Seen status does not affect the timeline.
- **Removal.** Removing a movie from the watchlist takes it off the timeline, unless a followed person's
  credit keeps it there.
- **Cursors.** Existing cursors stay valid: they encode a `(release_date, id)` position and guest/query
  scope, not membership, and the query already enforces scope independently.

## Design

1. **Timeline eligibility (`timeline_repository.py`).** Extend `_ELIGIBLE` with a second branch:

   ```sql
   movies.release_date IS NOT NULL AND (
       EXISTS (
           SELECT 1 FROM credits
           JOIN follows ON follows.person_id = credits.person_id
           WHERE credits.movie_id = movies.id AND follows.profile_id = :profile_id
       )
       OR EXISTS (
           SELECT 1 FROM watchlist
           WHERE watchlist.movie_id = movies.id AND watchlist.profile_id = :profile_id
       )
   )
   ```

   Because every scan and probe goes through `_ELIGIBLE`, and the storyline filter is appended to it, no
   other statement changes. The watchlist primary key `(profile_id, movie_id)` serves the new probe.

2. **Overview embeddings (`overview_embedding_repository.py`).** The worker's `_PENDING` visibility check
   gains the same `OR EXISTS (SELECT 1 FROM watchlist WHERE watchlist.movie_id = movies.id)`, across all
   guests, as the existing follows branch is. Caps, batching and the never-replace rule are unchanged.

3. **Embedding trigger.** `SaveMovie` gains an optional `on_committed` callback, like `FollowPerson`, called
   after a successful commit (a callback error must not fail the save). The composition root wires it to
   `embedding_worker.request`. Remove and set-seen need no trigger.

4. **Docs.** Update [timeline architecture](../../architecture/timeline.md) and
   [watchlist architecture](../../architecture/watchlist.md) with the new eligibility rule and trigger.

## Approaches

- **Selected: widen the backend eligibility rule.** One predicate change gives the combined set to every
  read mode, probe and the storyline filter, with no contract or client change.
- **Rejected: merge the watchlist into the timeline on the client.** The owner requires the backend to
  return the combined set; client merging cannot page or filter correctly across both sources.
- **Rejected: a materialised per-guest timeline table.** Adds write paths and consistency work out of
  proportion to one extra indexed `EXISTS` probe.

## Verification (builder's call on detail)

- Integration tests on disposable PostgreSQL: watchlist-only movies appear in order across initial, older,
  newer, future-boundary and anchored reads; a movie both followed and saved appears once; undated
  watchlist movies are excluded; another guest's watchlist never leaks in; removal takes a watchlist-only
  movie off; storyline search finds an embedded watchlist-only movie.
- Embedding worker: a watchlist-only dated movie with an overview is pending; `SaveMovie` calls
  `on_committed` only after a commit, and a callback error does not fail the save.
- An e2e test (fixture provider): save a movie from Movies search, open Timeline, and see it in date
  position.

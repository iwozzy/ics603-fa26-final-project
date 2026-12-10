# F009 follow-up: clearing a search restores the pre-search position

## Intent

Today, clearing a timeline search reloads the unfiltered timeline from the top. A guest who searched while
deep in their timeline loses their place. Clearing should return them to the movie they were looking at
before they searched, at the same offset. This is a quality-of-life improvement to F009.

## Goals

- Clearing a search (pressing × or emptying the field) restores the unfiltered timeline at the guest's
  pre-search position: the same movie at the same offset from the top of the list.
- The position is the one from before the **first** search in a run. Starting a new search from inside the
  results keeps the original saved position.
- The saved position survives tab switches while a search is active.

## Must keep working

- **Tab return inside a search:** switching tabs while a search is active, then coming back, returns the
  guest to their place in the **filtered** results, as it does today. The saved pre-search position is a
  separate value from the live `anchor` that tab return uses, and it never replaces that anchor.
- Submitting a search still scrolls to the top of the results.
- A failed clear-back load still blanks the rows.
- Paging inside the results is unchanged.

## Non-goals

- Restoring the old rows instantly from memory without a network read.
- Restoring a position within an earlier search's results.
- Keeping the position across a reload. Reload already drops the search.

## Approaches

1. **Save the anchor and reuse the anchored refresh (chosen).** When a search starts from the unfiltered
   timeline, save the current anchor. On clear, run the existing anchored refresh with that anchor and a
   restoration to it, the same path tab return uses. If the movie is gone, `refreshedAnchor` falls back to
   the nearest surviving one. No new mechanism is needed, and it takes the same single network read as
   today's clear.
2. **Snapshot the unfiltered pages and restore them instantly.** Not chosen: the store would need a second
   copy of its list state, and the restored rows could be stale. It would also need a follow-up refresh
   anyway, just as tab return does.

## Design

- `TimelineStore` gains a private `preSearchAnchor: TimelineAnchor | null`.
- `submit()`: when `activeQuery` is null (the search starts from the unfiltered timeline), set
  `preSearchAnchor` to the current anchor before running the search. When a search is already active, leave
  it unchanged.
- `clear()`: when a search was active, run `refresh(preSearchAnchor, nextRestoration(preSearchAnchor))`
  with the failure-blanks-rows behaviour kept, then set `preSearchAnchor` to null. If `preSearchAnchor` is
  null (the search started before any rows had loaded), fall back to today's load from the top.
- Guest identity reset clears `preSearchAnchor`.
- Tab return (`enter()`) keeps using `state.anchor`. Inside a search, that is the position in the filtered
  results.

## Left to the builder

- Whether `submit()` takes the anchor from `state.anchor` or from a fresh viewport measurement
  (`captureAnchor()`) passed in by `TimelineScreen`. Use the fresh measurement if `state.anchor` can lag
  behind the visible row.
- How to split `RefreshOptions` so the clear-back read restores an anchor but still blanks the rows on
  failure.

## Tests

- **Store:**
  - Clear restores the pre-search anchor.
  - A second search keeps the first saved anchor.
  - Tab return inside a search restores the filtered position, and clearing afterwards still restores the
    pre-search position.
  - Clearing without a saved anchor goes to the top.
  - A failed clear-back load blanks the rows.
  - A guest reset drops the saved anchor.
- **E2E:** scroll down, search, clear, and check that the same movie is back at the top of the view. Also
  cover tab return inside a search.

## Docs to update

- The F009 design doc's "Clear" line.
- The client paragraph in `docs/architecture/timeline.md`.

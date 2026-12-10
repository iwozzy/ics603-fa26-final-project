# F009 follow-up: clearing a search restores the pre-search position — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Clearing a timeline search returns the guest to the movie and offset they were at before they
searched, instead of the top.

**Architecture:** `TimelineStore` saves the live `anchor` when a search starts from the unfiltered timeline.
On clear, it runs the existing anchored refresh with that anchor, the same path tab return uses, so the
viewport's restoration machinery scrolls back to it. The live `anchor` keeps its current meaning, so tab
return inside a search still restores the position in the results.

**Tech Stack:** TypeScript, React Native / Expo (web), Jest (`frontend`), Playwright (`e2e`).

**Spec:** `docs/superpowers/specs/2026-12-09-F009-clear-restores-position-design.md`

## Global Constraints

- Tab return inside a search must still restore the position in the **filtered** results.
- Submitting a search still scrolls to the top of the results (restoration with `anchor: null`).
- A failed clear-back load still blanks the rows (`items: []`, cursors null, `phase: 'failed'`).
- With no saved position, clearing still loads `{ mode: 'initial' }` and scrolls to the top.
- No changes to the backend, `TimelineScreen`, `TimelineList` or `useTimelineViewport`.

## Review Focus

1. **The guest scrolls the search results while the clear-back read is in flight.** Expected: the
   pre-search position still wins. Today `rememberAnchor(_, true)` aborts any refresh that has an anchor
   (the tab-return "movement supersedes" rule). Without a guard, that would abort the clear-back read and
   leave stale search rows on screen. Pinned by `movement_during_clear_back_does_not_abort_it` (Task 1).
2. **The pre-search anchor movie is also among the search results.** Expected: while the clear-back read
   loads, the list does not jump to that movie inside the search rows. The clear-back read publishes
   `restoration: null` while loading and only targets the anchor once the unfiltered rows land. Pinned by
   an assertion in `clear_restores_the_pre_search_position`.
3. **The pre-search movie is gone by the time the guest clears** (for example, unfollowed on another tab).
   Expected: the nearest surviving movie, through the existing `refreshedAnchor` fallback. Pinned by
   `clear_falls_back_when_the_pre_search_movie_is_gone`.
4. **The search failed (blank rows), then the guest clears.** Expected: they still return to the pre-search
   position. Pinned by `clear_after_a_failed_search_restores_the_pre_search_position`.
5. **A second search started from inside the results.** Expected: clearing still returns to the position
   from before the first search. Pinned by `a_second_search_keeps_the_first_pre_search_position`.

---

### Task 1: Store saves the pre-search anchor and clear restores it

**Files:**
- Modify: `frontend/src/application/timeline-store.ts`
- Test: `frontend/src/application/timeline-store.test.ts` (the `describe('storyline search')` block)
- Modify: `docs/superpowers/specs/2026-12-09-F009-timeline-semantic-search-design.md` (the **Clear** bullet,
  around line 164)
- Modify: `docs/architecture/timeline.md` (the client paragraph, around line 54)

**Interfaces:**
- Consumes: the existing `refresh(anchor, restoration, options)`, `refreshedAnchor`, `nextRestoration`.
- Produces: no public API change. `submit()`, `clear()`, `setDraft()`, `enter()` and `leave()` keep their
  signatures.

- [ ] **Step 1: Write the failing tests**

In the `storyline search` block, give `searched` an optional starting anchor so tests can search from a
scrolled position:

```ts
async function searched(query = 'alien', from: TimelineAnchor | null = null) {
  const fixture = await ready();
  if (from) fixture.store.rememberAnchor(from);
  // ...unchanged setDraft / submit / resolve(searchPage())
}
const alienAnchor: TimelineAnchor = { releaseDate: alienMovie.releaseDate, id: alienMovie.id, offset: -12 };
```

Rename the existing
`empty_draft_or_clear_drops_query_and_loads_unfiltered_without_spinner (%s)` to
`..._from_the_top_without_a_saved_position (%s)`. Its body stays as it is. `ready()` leaves `anchor: null`,
so it now covers the no-saved-position case.

Add these tests. Each resolves the clear-back call with
`page([savedMovie, olderMovie], { asOf: '2026-11-27', anchorIndex: 0 })` unless stated otherwise:

- `clear_restores_the_pre_search_position (%s)`, run with `test.each(['empty draft', 'clear'])` like the
  test above. Use `searched('alien', saved)`. Record `before = restoration.revision`, then clear.
  - Right after clearing:
    - `repository.calls.at(-1)!.query` equals
      `{ mode: 'anchor', anchor: { releaseDate: '2022-08-03', id: 123 } }` (no `q`).
    - The snapshot matches `{ draft: '', activeQuery: null, searching: false, restoration: null }`.
      This is Review Focus 2.
  - After the clear-back call resolves:
    - The snapshot matches `{ items: [savedMovie, olderMovie], anchor: saved, phase: 'ready' }`.
    - `restoration` equals `{ revision: expect.any(Number), anchor: saved }`, with a revision greater than
      `before`.
- `a_second_search_keeps_the_first_pre_search_position`: use `searched('alien', saved)`, then
  `rememberAnchor(alienAnchor)`, `setDraft('alien queen')`, submit and resolve `searchPage([otherMovie])`.
  Then `clear()`. The last query's `anchor` is `{ releaseDate: '2022-08-03', id: 123 }`.
- `tab_return_inside_a_search_keeps_its_place_then_clear_restores_the_pre_search_position`:
  1. Start from `searched('alien', saved)`.
  2. Call `rememberAnchor(alienAnchor)`, then `leave(alienAnchor)`, then `enter()`.
  3. The return query equals `{ mode: 'anchor', anchor: { releaseDate: alienMovie.releaseDate, id: alienMovie.id }, q: 'alien' }`.
  4. Resolve `page([alienMovie], { anchorIndex: 0 })`. `restoration.anchor` equals `alienAnchor`.
  5. Then `clear()`. The query's `anchor` is `{ releaseDate: '2022-08-03', id: 123 }`.
  6. After it resolves, `anchor` equals `saved`.
- `clear_falls_back_when_the_pre_search_movie_is_gone`: use `searched('alien', saved)`, then `clear()`.
  Resolve `page([olderMovie], { anchorIndex: 0 })`. `anchor` and `restoration.anchor` equal
  `{ id: 34, releaseDate: '2001-09-26', offset: 0 }`.
- `clear_after_a_failed_search_restores_the_pre_search_position`:
  1. `ready()`, `rememberAnchor(saved)`, `setDraft('alien')`, submit, and reject the search call.
  2. Check that `items` is `[]`.
  3. `clear()`. The query's `anchor` is `{ releaseDate: '2022-08-03', id: 123 }`.
  4. After it resolves, `anchor` equals `saved`.
- `movement_during_clear_back_does_not_abort_it`: use `searched('alien', saved)`, then
  `const clearing = store.clear()`.
  1. Take `const call = repository.calls.at(-1)!`.
  2. Call `store.rememberAnchor(alienAnchor, true)`. `call.signal.aborted` is `false`.
  3. Resolve `call` and await `clearing`, then `await store.settleScroll()`.
  4. `anchor` equals `saved`, and `repository.calls.at(-1)` is still `call`, so there was no replacement
     read.
- Extend the existing `failed_clear_back_load_blanks_rows`: run it from `searched('alien', saved)` as
  well, with `test.each([null, saved])`. The same blank-rows expectations hold for both.

- [ ] **Step 2: Run the tests and check that they fail**

Run: `npm --prefix frontend test -- timeline-store`
Expected: the new tests FAIL, because the clear queries are `{ mode: 'initial' }` and the restored `anchor`
is `null`. Every existing test, including the renamed one, still passes.

- [ ] **Step 3: Implement in `frontend/src/application/timeline-store.ts`**

- Add a private field `preSearchAnchor: TimelineAnchor | null = null`. It holds the live `anchor` from
  when a search started from the unfiltered timeline. It is kept separate from `state.anchor` so that tab
  return inside a search keeps its place in the results.
- `submit()`: after the trim and duplicate checks, and before `publish`, if `this.state.activeQuery === null`
  then set `this.preSearchAnchor = this.state.anchor`.
  - Use `state.anchor` rather than a fresh viewport measurement. `TimelineList` reports every user scroll
    through `rememberAnchor(_, true)`, so it is current at submit time.
- `clear()`: when a search was active, take `const anchor = this.preSearchAnchor`, set
  `this.preSearchAnchor = null`, and run `refresh(anchor, null, { replacing: true })`. Passing `null` as
  the loading restoration keeps the viewport off the anchor while the search rows are still on screen.
  The success branch already publishes `nextRestoration(nextAnchor)`.
- Rename `RefreshOptions.resetToTop` to `replacing: boolean`. Its comment: "A search or clear-back load
  replaces the rows; its failure blanks them and it ends `searching`." Behaviour at both uses is
  unchanged. `submit()` passes `{ replacing: true }`.
- Store `replacing` on `refreshRead` next to `anchor`. In `rememberAnchor`, apply the "movement
  supersedes" branch only when `this.refreshRead?.anchor && !this.refreshRead.replacing` (Review Focus 1).
- `resetIdentity()`: set `this.preSearchAnchor = null`, so no movie id from the old guest survives. It is
  not separately testable, because a new search from the unfiltered timeline always overwrites it.

- [ ] **Step 4: Run the tests and check that they pass**

Run: `npm --prefix frontend test -- timeline-store && npm --prefix frontend run typecheck && npm --prefix frontend run lint`
Expected: all PASS, no type errors, zero lint warnings.

- [ ] **Step 5: Update the docs**

- F009 design, **Clear** bullet: replace "runs an unfiltered `initial` read and scrolls to the top" with
  "runs an unfiltered read anchored on the position saved when the search started from the unfiltered
  timeline, and restores that movie and offset (top if none was saved; see
  `2026-12-09-F009-clear-restores-position-design.md`)".
- `docs/architecture/timeline.md`, client paragraph, after "Paging and the anchored tab-return refresh
  carry `q`.": add "A search started from the unfiltered timeline saves its anchor. Clearing reloads
  around it and restores that movie and offset, or the top if none was saved. A later search from the
  results keeps the first saved anchor."

- [ ] **Step 6: Commit**

```bash
git add frontend/src/application/timeline-store.ts frontend/src/application/timeline-store.test.ts \
  docs/superpowers/specs/2026-12-09-F009-timeline-semantic-search-design.md docs/architecture/timeline.md
git commit -m "feat(web): restore the pre-search timeline position when a search is cleared"
```

### Task 2: E2E coverage in the browser

**Files:**
- Modify: `e2e/tests/timeline-search.spec.ts`

**Interfaces:**
- Consumes: Task 1's behaviour. From `../support/timeline.ts`, also import `visibleAnchor` and `staysAt`.
  `visibleAnchor(page)` returns `{ id, y }` for the first visible row. `staysAt(page, id, y)` asserts that
  the row settles within 2 px of `y`.

- [ ] **Step 1: Write the test**

`test('clear returns to the pre-search position; a tab return inside a search keeps its place in the results', ...)`
follows the pattern of the first test in the file:

1. Set up with `storyline(64000, 50, 2)`, a new person id, `posters`, `prepare` with
   `embeddingAxes(AXES)`, `follow`, `hydrated(page, 1, 50, false)` and `searchable(page, QUERY, 25)`, then
   `enter`.
2. Run `wheel(page, 900)` and `settledLayout`. Record `const before = await visibleAnchor(page)`.
3. `search(page, QUERY)`, then `onlyMatches`. `scrollTop` is `0`.
4. Run `wheel(page, 300)` and `settledLayout`. Record `const inResults = await visibleAnchor(page)`.
5. Click `nav(page, 'Search')`. Wait on
   `timelineResponse(page, p => p.get('q') === QUERY && p.get('anchor_id') === String(inResults.id))`,
   then click `nav(page, 'Timeline')`. The response status is 200.
   - Then `staysAt(page, inResults.id, inResults.y)`, and the field has the value `QUERY`.
6. Wait on `timelineResponse(page, p => !p.has('q') && p.get('anchor_id') === String(before.id))`, then
   click `Clear search`. The response status is 200.
   - Then `staysAt(page, before.id, before.y)`, and `headings` includes at least one `/^Other /` title.

- [ ] **Step 2: Run the file**

Run: `npm --prefix e2e test -- tests/timeline-search.spec.ts`. The stack must already be running, as for
`make test-e2e`.
Expected: all four tests PASS. The existing clear test now sends an anchored unfiltered read, which still
satisfies its `!params.has('q')` predicate.

- [ ] **Step 3: Commit**

```bash
git add e2e/tests/timeline-search.spec.ts
git commit -m "test(e2e): cover clearing a timeline search back to the pre-search position"
```

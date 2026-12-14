# Tap a Row Again to Hide Its Actions — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** On touch, a tap on the row whose actions are showing hides them, unless the tap lands on one of those actions.

**Architecture:** `RevealActionList` already owns the one selected row. Its `onTouchSelect` becomes a toggle. On web, `RevealActionRow` reports every lifted touch tap, including taps that land on its buttons, so each revealed action marks the pointer-up as its own and the row skips reporting a marked tap. On native, an inner button's press never reaches the row's `Pressable`, so the list toggle is enough.

**Tech Stack:** React Native + react-native-web 0.21 (Expo), Jest with `@testing-library/react-native` (no DOM: `document` is undefined), Playwright e2e.

**Spec:** `docs/superpowers/specs/2026-12-13-row-action-toggle-design.md`

## Global Constraints

- Applies to every `RevealActionList` user: Search Movies, Watchlist (Saved, Seen, Suggested), Cast & Crew search, Following. No per-screen switch.
- Unchanged: tap elsewhere dismisses; one open row at a time; a first tap on a hidden button only reveals; hover and keyboard reveal; the 10 px movement threshold for what counts as a tap.
- A tap on a revealed status ("Added", "Seen ✔", "Following") does not hide the actions.
- On web, a tap on the fade between the row text and the buttons is a tap on the row, so it hides the actions.

## Review Focus

1. **An action that changes kind mid-tap.** Tapping Add + turns it into the "Added" status. The actions must stay shown. *Test: Task 1, `a tap on a revealed action or status keeps the actions shown`.*
2. **The action mark leaking into the next tap.** After a tap on an action, the next tap on the row text must still hide the actions. *Test: same test, final assertion.*
3. **A drag that starts on the selected row.** A scroll must not hide the actions. *Test: Task 1, `a drag across the selected row keeps its actions shown`.*
4. **A tap on the fade beside the buttons (web).** It must hide the actions, because the backdrop passes taps through. *Test: Task 2, movie e2e.*
5. **Native presses.** Pressing the row toggles; pressing a button activates it without hiding the group. *Test: Task 1, `native: pressing the selected row again hides its actions; pressing an action does not`.*

---

### Task 1: Toggle the selection and ignore taps on revealed actions

**Files:**
- Modify: `frontend/src/adapters/inbound/ui/RevealActionList.tsx` (the `onTouchSelect` passed to each row)
- Modify: `frontend/src/adapters/inbound/ui/RevealActionRow.tsx` (action `Pressable`s, web `onPointerDown`/`onPointerUp`, doc comment)
- Test: `frontend/src/adapters/inbound/ui/MovieSearchResults.test.tsx`
- Test: `frontend/src/adapters/inbound/ui/SearchResults.test.tsx`

**Interfaces:**
- Consumes: nothing new.
- Produces: no prop or type changes. `RevealActionRow`'s `onTouchSelect(rowId)` now means "the row was tapped", and the list decides whether that selects or clears.

- [ ] **Step 1: Write the failing tests in `MovieSearchResults.test.tsx`**

Use the file's existing `pointer`, `row`, `labels` and `setup` helpers. Add a local `tap(node)` that fires `pointerDown` then `pointerUp` with `pointer()`.

```tsx
test('a second tap on the selected movie hides its actions and a third shows them', async () => {
  const { unmount, store } = await setup([movie(1)]);
  const add = () => row(0).getByRole('button', { name: 'Add +' });
  await tap(row(0).getByText('Movie 1')); expect(add()).toHaveStyle({ opacity: 1 });
  await tap(row(0).getByText('Movie 1')); expect(add()).toHaveStyle({ opacity: 0, pointerEvents: 'none' });
  await tap(row(0).getByText('Movie 1')); expect(add()).toHaveStyle({ opacity: 1 });
  await unmount(); store.stop();
});

test('a tap on a revealed action or status keeps the actions shown', async () => {
  const { unmount, store } = await setup([movie(1)]);
  await tap(row(0).getByText('Movie 1'));
  const add = row(0).getByRole('button', { name: 'Add +' });
  await tap(add); await fireEvent.press(add);
  expect(labels(0)).toEqual(['Added', 'Seen?']);
  expect(row(0).getByRole('button', { name: 'Seen?' })).toHaveStyle({ opacity: 1 });
  await tap(row(0).getByRole('status'));
  expect(row(0).getByRole('status')).toHaveStyle({ opacity: 1 });
  await tap(row(0).getByText('Movie 1'));
  expect(row(0).getByRole('button', { name: 'Seen?' })).toHaveStyle({ opacity: 0 });
  await unmount(); store.stop();
});

test('a drag across the selected row keeps its actions shown', async () => {
  const { unmount, store } = await setup([movie(1)]);
  const name = row(0).getByText('Movie 1');
  await tap(name);
  await fireEvent(name, 'pointerDown', pointer()); await fireEvent(name, 'pointerMove', { ...pointer(), clientX: 30 }); await fireEvent(name, 'pointerUp', { ...pointer(), clientX: 30 });
  expect(row(0).getByRole('button', { name: 'Add +' })).toHaveStyle({ opacity: 1 });
  await unmount(); store.stop();
});

test('native: pressing the selected row again hides its actions; pressing an action does not', async () => {
  jest.replaceProperty(Platform, 'OS', 'ios');
  const { unmount, store } = await setup([movie(1)]);
  await fireEvent.press(row(0).getByText('Movie 1'));
  await fireEvent.press(row(0).getByRole('button', { name: 'Add +' }));
  expect(labels(0)).toEqual(['Added', 'Seen?']);
  expect(row(0).getByRole('button', { name: 'Seen?' })).toHaveStyle({ opacity: 1 });
  await fireEvent.press(row(0).getByText('Movie 1'));
  expect(row(0).getByRole('button', { name: 'Seen?' })).toHaveStyle({ opacity: 0 });
  await unmount(); store.stop();
});
```

If Jest refuses to replace `Platform.OS` a second time (the file's `beforeEach` already replaced it), put the native test in a `describe` with its own `beforeEach` that sets `'ios'`. If the save needs the profile store to settle before `labels` updates, `await act(flush)` as the neighbouring tests do.

- [ ] **Step 2: Write the failing test in `SearchResults.test.tsx`**

```tsx
test('a second tap on the selected person hides Follow +; a tap on Following does not', async () => {
  const { fake, store, unmount } = await setup([1]);
  const action = () => within(screen.getByTestId('search-result-0')).getByRole('button');
  await tap('Person 1'); expect(action()).toHaveStyle({ opacity: 1 });
  await tap('Person 1'); expect(action()).toHaveStyle({ opacity: 0 });
  await tap('Person 1');
  const button = action();
  await fireEvent(button, 'pointerDown', pointer()); await fireEvent(button, 'pointerUp', pointer()); await fireEvent.press(button);
  await act(flush); expect(fake.followCalls).toHaveLength(1);
  const status = within(screen.getByTestId('search-result-0')).getByRole('status');
  expect(status).toHaveStyle({ opacity: 1 });
  await fireEvent(status, 'pointerDown', pointer()); await fireEvent(status, 'pointerUp', pointer());
  expect(status).toHaveStyle({ opacity: 1 });
  await unmount(); store.stop();
});
```

- [ ] **Step 3: Run the new tests and confirm they fail**

Run: `cd frontend && npx jest MovieSearchResults SearchResults.test -t "second tap|revealed action|drag across|native: pressing"`
Expected: the "second tap" tests, the final assertion of "a tap on a revealed action", and the native test FAIL (opacity stays 1). The drag test passes already; it guards against a regression.

- [ ] **Step 4: Make `onTouchSelect` a toggle in `RevealActionList.tsx`**

`onTouchSelect={id => setSelection(selected === id ? null : { items, key: resultSetKey, rowId: id })}`.

- [ ] **Step 5: Mark taps on revealed actions in `RevealActionRow.tsx`**

- Add `const actionTap = useRef(false);`.
- On both the status and the button `Pressable`, add `onPointerUp={revealed ? () => { actionTap.current = true; } : undefined}`. Hidden actions get no handler: in the browser they let presses through, and in tests the event must reach the row.
- In the web `down` handler, set `actionTap.current = false` first, before the `active` check.
- In the web `onPointerUp`, read and clear the mark (`const onAction = actionTap.current; actionTap.current = false;`), then call `onTouchSelect(rowId)` only when `!onAction` and the existing conditions hold.
- Don't call `stopPropagation`. The row's `onPointerUp` must still run and clear `gesture`.
- Update the component's doc comment: actions reveal on hover, keyboard focus, or a touch tap, and a second tap on the row hides them.

- [ ] **Step 6: Run the whole frontend suite, typecheck and lint**

Run: `cd frontend && npx jest && npm run typecheck && npm run lint`
Expected: all pass. If an existing touch test fails, check it against the spec's Goals. Only a test that asserted "a second tap on the same row keeps it shown" may change. Any other failure is a bug in Steps 4–5.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/adapters/inbound/ui/RevealActionList.tsx frontend/src/adapters/inbound/ui/RevealActionRow.tsx frontend/src/adapters/inbound/ui/MovieSearchResults.test.tsx frontend/src/adapters/inbound/ui/SearchResults.test.tsx
git commit -m "feat(web): tap a row again to hide its actions"
```

### Task 2: Real-touch e2e coverage

**Files:**
- Modify: `e2e/tests/save-movies.spec.ts` (new test after `touch first tap reveals and second tap saves`)
- Modify: `e2e/tests/follow-people.spec.ts` (new test after `follow people touch reveals first, switches, dismisses and scrolls without activation`)

**Interfaces:**
- Consumes: Task 1's behaviour. The existing helpers are `open`, `search`, `persisted`, `row`, `watchlistResponse` in `save-movies.spec.ts`, and `search`, `row` in `follow-people.spec.ts`. The touch context setup is copied from the neighbouring touch test: `browser.newContext({ baseURL: 'http://127.0.0.1:18080', hasTouch: true, viewport: { width: 375, height: 700 } })`, closed in `finally`.

- [ ] **Step 1: Add `touch tap on the selected movie hides its actions; taps on its actions do not` to `save-movies.spec.ts`**

Tap the row with `page.touchscreen.tap(box.x + 20, box.y + 20)` on `row(page)`'s bounding box. Assert visibility with `toHaveCSS('opacity', …)` on `Add +`, and later on `Seen?`. The sequence:
- tap the row → `'1'`; tap the row → `'0'`; tap the row → `'1'`
- `add.tap()` → POST 200, `getByRole('status')` has text `Added`, `Seen?` opacity `'1'`
- `status.tap()` → `Seen?` still `'1'`
- tap inside the fade at `(backdrop.x + 10, backdrop.y + backdrop.height / 2)`, using `row(page).getByTestId('action-backdrop')`'s box → `Seen?` `'0'`
- the POST count went up by exactly 1

- [ ] **Step 2: Add `touch tap on the selected person hides Follow +; a tap on Following does not` to `follow-people.spec.ts`**

Use `row(page).getByText('Tom Skerritt')` as the row tap target. The sequence:
- tap → `Follow +` opacity `'1'`; tap → `'0'`; tap → `'1'`
- `action.tap()` → POST 200
- `row(page).getByRole('status')` opacity `'1'`; `status.tap()` → still `'1'`
- tap the name → status `'0'`
- exactly one POST

- [ ] **Step 3: Run the new e2e tests**

Run: `cd e2e && npx playwright test tests/save-movies.spec.ts tests/follow-people.spec.ts -g "hides"`
Expected: 2 passed. Then run both files whole to confirm the neighbouring touch tests still pass.

- [ ] **Step 4: Commit**

```bash
git add e2e/tests/save-movies.spec.ts e2e/tests/follow-people.spec.ts
git commit -m "test(e2e): real-touch toggle of row actions for movies and people"
```

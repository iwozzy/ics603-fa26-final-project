# About Modal Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Pressing the Lumière wordmark opens a small, dismissable About dialog crediting TMDB.

**Architecture:** A new `AboutModal` UI component mirrors `MovieDetailsModal`'s modal,
overlay, backdrop and card. `AppShell` wraps the existing `Logo` in a `Pressable` that
renders and focuses exactly like the plain wordmark, and mounts `AboutModal` while open.

**Tech Stack:** Expo / React Native (react-native-web), Jest with `@testing-library/react-native`.

**Spec:** `docs/superpowers/specs/2026-12-18-about-modal-design.md`

## Global Constraints

- Notice text, verbatim: `This product uses the TMDB API but is not endorsed or certified by TMDB.`
- No visual change to the wordmark: no focus ring, no pointer cursor, no hover or pressed styling.
- The wordmark is not a keyboard tab stop.
- No new dependencies. Logo asset at `frontend/src/adapters/inbound/ui/assets/tmdb-logo.svg`, loaded with `require('./assets/tmdb-logo.svg')` (an `import` fails `tsc`).
- `Logo.tsx` and `MovieDetailsModal.tsx` are not modified.
- Run commands from `frontend/` unless stated; `make lint` from the repo root runs Ruff formatting and can edit files.

## Review Focus

- Narrow (top bar) layout: the wordmark opens the dialog there too. Test in Task 2.
- Reopening after a dismissal: the dialog shows again, each time. Test in Task 2.
- The press area stretching across the whole sidebar width, so clicking empty sidebar space opens About. Pinned by the `alignSelf: 'flex-start'` style assertion in Task 2.
- The notice following the theme rather than a hard-coded colour, so it stays readable in dark mode. Test in Task 1 (asserts `light.muted` under the default light theme).
- Mouse click on web focusing the `tabIndex=-1` element and drawing an outline. Pinned by the `outlineWidth: 0` style assertion in Task 2, and checked in the browser in Task 2.

---

### Task 1: AboutModal component

**Files:**
- Create: `frontend/src/adapters/inbound/ui/assets/tmdb-logo.svg` (copy of `docs/samples/api/tmdb/tmdb-logo.svg`)
- Create: `frontend/src/adapters/inbound/ui/AboutModal.tsx`
- Test: `frontend/src/adapters/inbound/ui/AboutModal.test.tsx`

**Interfaces:**
- Produces: `export function AboutModal({ onClose }: { onClose(): void })`, rendered only while open (the caller mounts and unmounts it, like `MovieDetailsModal`).
- Accessibility hooks later tasks and tests rely on: the card has `testID="about"`, `role="dialog"`, `aria-modal`, `aria-label="About Lumière"`; the backdrop `Pressable` has `accessibilityLabel="Close about"`; the logo `Image` has `accessibilityLabel="TMDB logo"`.

- [ ] **Step 1: Copy the asset**

Run (repo root): `mkdir -p frontend/src/adapters/inbound/ui/assets && cp docs/samples/api/tmdb/tmdb-logo.svg frontend/src/adapters/inbound/ui/assets/tmdb-logo.svg`

- [ ] **Step 2: Write the failing tests** in `AboutModal.test.tsx`

```tsx
test('shows the TMDB notice verbatim, in the theme muted colour', async () => {
  await render(<AboutModal onClose={jest.fn()} />);
  const notice = screen.getByText('This product uses the TMDB API but is not endorsed or certified by TMDB.');
  expect(StyleSheet.flatten(notice.props.style)).toMatchObject({ color: light.muted });
});

test('shows a small TMDB logo at its own aspect ratio', async () => {
  await render(<AboutModal onClose={jest.fn()} />);
  const logo = StyleSheet.flatten(screen.getByLabelText('TMDB logo').props.style);
  expect(logo.height).toBe(16);
  expect(logo.width).toBeCloseTo(16 * 273.42 / 35.52, 0);
});

test('is a modal dialog named About Lumière', async () => {
  await render(<AboutModal onClose={jest.fn()} />);
  const card = screen.getByTestId('about');
  expect(card.props.role).toBe('dialog');
  expect(card.props['aria-label']).toBe('About Lumière');
});

test('backdrop press and onRequestClose call onClose; pressing the card does not', async () => {
  const onClose = jest.fn();
  await render(<AboutModal onClose={onClose} />);
  await fireEvent.press(screen.getByText('This product uses the TMDB API but is not endorsed or certified by TMDB.'));
  expect(onClose).not.toHaveBeenCalled();
  await fireEvent.press(screen.getByLabelText('Close about', { includeHiddenElements: true }));
  expect(onClose).toHaveBeenCalledTimes(1);
  const modal = screen.container.queryAll(node => typeof node.type === 'string' && node.type.endsWith('Modal'))[0];
  await act(() => modal.props.onRequestClose());
  expect(onClose).toHaveBeenCalledTimes(2);
});
```

Imports: `act, fireEvent, render, screen` from `@testing-library/react-native`, `StyleSheet` from `react-native`, `light` from `./theme`.

- [ ] **Step 3: Run the tests to see them fail**

Run: `npx jest src/adapters/inbound/ui/AboutModal.test.tsx`
Expected: FAIL, `Cannot find module './AboutModal'`.

- [ ] **Step 4: Implement `AboutModal({ onClose })` in `AboutModal.tsx`**

Mirror `MovieDetailsModal`'s outer structure: `<Modal transparent visible animationType="fade" onRequestClose={onClose}>`, a centred overlay, a backdrop `Pressable` filling it (`StyleSheet.absoluteFill`, `backgroundColor: 'rgba(20, 17, 15, 0.3)'`), and the card (`borderRadius: 6`, `overflow: 'hidden'`, `backgroundColor: colors.background`, `boxShadow: '0 24px 70px rgba(0, 0, 0, 0.35)'`). Keep a local copy of these styles; don't edit `MovieDetailsModal`. Card width is `Math.min(320, window.width - 48)` from `useWindowDimensions`, with no fixed height. Inside the card, with padding 24 and a 16 gap: `<Image accessibilityLabel="TMDB logo" source={require('./assets/tmdb-logo.svg')} resizeMode="contain" style={{ width: 16 * 273.42 / 35.52, height: 16 }} />`, then the notice `Text` in `type.hint` with `color: colors.muted`. Add a one-line doc comment as the other components have.

- [ ] **Step 5: Run the tests to see them pass**

Run: `npx jest src/adapters/inbound/ui/AboutModal.test.tsx`
Expected: PASS, 4 tests.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/adapters/inbound/ui/assets/tmdb-logo.svg frontend/src/adapters/inbound/ui/AboutModal.tsx frontend/src/adapters/inbound/ui/AboutModal.test.tsx
git commit -m "Add About modal crediting TMDB"
```

### Task 2: Open About from the wordmark

**Files:**
- Modify: `frontend/src/adapters/inbound/ui/AppShell.tsx:17` (the brand `View`), plus state and styles
- Test: `frontend/src/adapters/inbound/ui/AppShell.test.tsx`

**Interfaces:**
- Consumes: `AboutModal({ onClose })` and its `testID="about"` / `"Close about"` hooks from Task 1.
- Produces: the wordmark wrapper `Pressable` with `accessibilityRole="button"`, `accessibilityLabel="About Lumière"`.

- [ ] **Step 1: Write the failing tests** in `AppShell.test.tsx`

```tsx
const wordmark = () => screen.getByRole('button', { name: 'About Lumière' });

test.each([false, true])('pressing the wordmark opens About; the backdrop closes it; it reopens (narrow: %s)', async narrow => {
  mockNarrow = narrow;
  await render(<AppShell><Text>Content</Text></AppShell>);
  expect(screen.queryByTestId('about')).toBeNull();
  await fireEvent.press(wordmark());
  expect(screen.getByTestId('about')).toBeTruthy();
  await fireEvent.press(screen.getByLabelText('Close about', { includeHiddenElements: true }));
  expect(screen.queryByTestId('about')).toBeNull();
  await fireEvent.press(wordmark());
  expect(screen.getByTestId('about')).toBeTruthy();
});

test('the wordmark is never a tab stop and looks exactly like the plain logo', async () => {
  await render(<AppShell><Text>Content</Text></AppShell>);
  expect(wordmark().props.tabIndex).toBe(-1);
  expect(wordmark().props.focusable).toBe(false);
  expect(StyleSheet.flatten(wordmark().props.style)).toEqual({ alignSelf: 'flex-start', cursor: 'auto', outlineWidth: 0 });
  await fireEvent(wordmark(), 'focus');
  expect(StyleSheet.flatten(wordmark().props.style)).toEqual({ alignSelf: 'flex-start', cursor: 'auto', outlineWidth: 0 });
});
```

Keep the existing "the brand is the gold-accent logo, read once" test passing unchanged.

- [ ] **Step 2: Run the tests to see them fail**

Run: `npx jest src/adapters/inbound/ui/AppShell.test.tsx`
Expected: the new tests FAIL, unable to find role `button` named `About Lumière`.

- [ ] **Step 3: Implement in `AppShell.tsx`**

Add `const [about, setAbout] = useState(false)`. Inside the existing brand `View`, wrap `<Logo narrow={narrow} />` in `<Pressable accessibilityRole="button" accessibilityLabel="About Lumière" focusable={false} tabIndex={-1} onPress={() => setAbout(true)} style={styles.wordmark}>`. Add `wordmark: { alignSelf: 'flex-start', cursor: 'auto', outlineWidth: 0 }` to `createStyles`, as a static style rather than a function of press state. Render `{about && <AboutModal onClose={() => setAbout(false)} />}` as the last child of the shell `View`. Add a comment by the `Pressable` saying why `tabIndex` and `cursor` are set: react-native-web's `Pressable` ignores `focusable` and forces a pointer cursor.

- [ ] **Step 4: Run the frontend tests to see them pass**

Run: `npx jest`
Expected: PASS, all suites, including `Logo.test.tsx` and `AboutModal.test.tsx`.

- [ ] **Step 5: Lint and typecheck**

Run (repo root): `make lint`
Expected: exits 0. Ruff may reformat Python files; there should be no frontend changes beyond this task.

- [ ] **Step 6: Browser check**

Start the web app (`npx expo start --web` from `frontend/`, or `make dev` from the root) and, in a desktop-width window and in a window under 600 px wide:
- Hovering the wordmark shows the same cursor as before (no pointer hand).
- Clicking it opens the About dialog with the TMDB logo and notice, and the wordmark shows no outline.
- Clicking the backdrop closes it, and pressing Escape also closes it.
- Clicking empty sidebar space beside or below the wordmark does nothing.
- Starting from the page top, Tab goes straight to the Search link, skipping the wordmark.

Stop the server you started.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/adapters/inbound/ui/AppShell.tsx frontend/src/adapters/inbound/ui/AppShell.test.tsx
git commit -m "Open About from the Lumière wordmark"
```

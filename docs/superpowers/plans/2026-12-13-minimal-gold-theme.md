# Minimal Gold Theme Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Restyle the whole frontend in the approved "Minimal, gold accent" look (warm paper or warm black, Instrument Serif and Inter, one gold accent), with no change in behaviour.

**Architecture:** `theme.ts` stays the colour source (warm palette plus a new `accent`). A new sibling, `typography.ts`, holds font families and a type scale. Two new shared pieces, `SelectionMark` and `Pill`, carry the selection line and the four action styles, and `Logo` draws the gold-accented wordmark. Components then move onto these, one area per task. Fonts are bundled with `expo-font` and `@expo-google-fonts/*` and loaded in `_layout.tsx` before first render.

**Tech Stack:** Expo / React Native 0.88 with react-native-web 0.21. Jest (`jest-expo` preset) with `@testing-library/react-native`; style assertions use `StyleSheet.flatten(element.props.style)`. Playwright e2e.

**Spec:** `docs/superpowers/specs/2026-12-13-minimal-gold-theme-design.md`. Read it first; its tables are the source of every value below.

**Status:** approved by the owner, 2026-12-13.

## Global Constraints

- Branch `style/theme`, one commit per task.
- No behaviour, layout-structure or copy changes, except the owner's check-mark decision: done states read **"Following ✓", "Added ✓", "Seen ✓"**, with the ✓ last and in gold. "Seen ✔" disappears everywhere: visible text, accessible names and tests.
- Gold (`colors.accent`) is used only for the selection line, the logo's accent, the ✓ in done states, and focus. It is never a fill behind text or a large area.
- Never pair `fontWeight` with a `typography.ts` family. The weight is in the family name (`Inter_600SemiBold` and so on), because native platforms resolve each weight as its own family.
- Contrast against both `background` and `surface`: text roles (text, heading, body, secondary, muted, hint, icon) ≥ 4.5:1, `accent` ≥ 3:1, `placeholder` ≥ 2.8:1 (today's is 2.88).
- Every pressable keeps a hit area at least 44 px tall.
- Portraits are never desaturated. Posters and the poster strip keep their colours. Nothing in the app's own palette is a cool grey, pure white or pure black.
- Fonts are bundled. Nothing is fetched from Google at runtime.
- Gates: `make lint` and `make test` clean, `make test-e2e` passing.

## Review Focus

1. **Fonts not loaded yet, or failing to load.** The first paint must be the warm background, never a white flash or system-font text that jumps. A load error must still render the app (in system fonts) instead of a blank screen forever. *Test in Task 2.*
2. **Narrow phones (320 px) with the bigger serif tabs.** "Saved / Seen / Suggested" and "Cast & Crew / Movies" must fit on one line without overflowing sideways, and so must the top bar's logo plus four links. *Test in Task 4 (tab sizes chosen by width) and Task 8 (visual check at 320 px).*
3. **Keyboard focus on every restyled control** (nav links, tabs, pills, ×, search buttons, field). Focus must still be visible, now in gold, including on statuses, which have no border. *Tests in Tasks 4 and 5.*
4. **Long names and titles in the serif at 26 px.** Rows must not overlap the revealed action pills, and the modal's fixed 3.6-row credits height must still show a cut-off row once rows gain a divider (`CREDIT_ROW_HEIGHT` + 1). *Test in Task 6.*
5. **Undo controls stay discoverable.** In the modal and on Watchlist Seen, "Added ✓" and "Seen ✓" are still buttons with an outline and a button role; only search and Suggested statuses are plain text. *Tests in Task 5.*

---

### Task 1: Warm palette, gold accent and contrast guard

**Files:**
- Modify: `frontend/src/adapters/inbound/ui/theme.ts`
- Modify: `frontend/public/index.html` (page backgrounds and `theme-color`)
- Create test: `frontend/src/adapters/inbound/ui/theme.test.ts`

**Interfaces:**
- Produces: `ThemeColors` gains `accent: string`. `focus` equals `accent`. Exports `light` and `dark` (export them, so the test can read both) and a `contrastRatio(foreground: string, background: string): number` helper (WCAG relative luminance, hex input).

- [ ] **Step 1: Write the failing tests** in `theme.test.ts`:
  - `contrastRatio('#000000', '#ffffff')` is 21 and `contrastRatio('#a97b26', '#faf7f1')` is ≈ 3.54 (`toBeCloseTo(3.54, 1)`).
  - For each of `light` and `dark`, against both `background` and `surface`: text, heading, body, secondary, muted, hint and icon are ≥ 4.5; accent is ≥ 3; placeholder is ≥ 2.8.
  - `light.background === '#faf7f1'`, `dark.background === '#131110'`, `light.accent === '#a97b26'`, `dark.accent === '#dcb062'`, and `focus === accent` in both.
- [ ] **Step 2: Run them and watch them fail.** `npm --prefix frontend test -- theme.test` fails because `accent` and `contrastRatio` don't exist.
- [ ] **Step 3: Set the palette in `theme.ts`.**

| Role | Light | Dark |
|---|---|---|
| background | `#faf7f1` | `#131110` |
| surface | `#f1ece3` | `#1f1c19` |
| text, heading | `#1e1a16` | `#f3eee6` |
| body | `#3f3933` | `#d3ccc2` |
| secondary | `#5e564d` | `#b5ada2` |
| muted, hint, icon, spinner | `#6f665c` | muted/hint `#968d82`; icon/spinner `#b5ada2` |
| emptyHint | `#cdc4b8` | `#4a443e` |
| placeholder | `#958b80` | `#7d7469` |
| border, avatarBorder | `#d9d0c3` | `#3d3833` |
| divider | `#e6dfd4` | `#2c2825` |
| silhouette | `#a39a8f` | `#7d7469` |
| button | `#ece5da` | `#2c2825` |
| accent, focus | `#a97b26` | `#dcb062` |

  In `index.html`, set the page background to `#faf7f1` / `#131110` and `theme-color` to the same pair.
- [ ] **Step 4: Run `npm --prefix frontend test`.** The new tests pass. Fix any existing test that asserted an old colour by updating the colour, not by deleting the assertion.
- [ ] **Step 5: Commit:** `feat(web): warm palette with a gold accent`

### Task 2: Bundled fonts, type scale and the loading gate

**Files:**
- Modify: `frontend/package.json` and the lockfile, via `cd frontend && npx expo install expo-font @expo-google-fonts/instrument-serif @expo-google-fonts/inter`
- Create: `frontend/src/adapters/inbound/ui/typography.ts`
- Modify: `frontend/src/app/_layout.tsx`
- Create test: `frontend/src/app/_layout.test.tsx`

**Interfaces:**
- Produces, from `typography.ts`:
  - `fonts`: `{ serif: 'InstrumentSerif_400Regular', serifItalic: 'InstrumentSerif_400Regular_Italic', sans: 'Inter_400Regular', sansMedium: 'Inter_500Medium', sansSemiBold: 'Inter_600SemiBold' }`
  - `fontSources`: the map handed to `useFonts`, keyed by those names
  - `type`: a `Record<string, TextStyle>` with exactly these keys and values (from the spec's Type table):
    - `logo` (serifItalic 42, lineHeight 52), `logoNarrow` (serifItalic 28, lineHeight 35)
    - `navLink` (sans 15), `navLinkNarrow` (sans 14), `navLinkCurrent` (sansMedium; size comes from `navLink`)
    - `tabLarge` (serif 36), `tabLargeNarrow` (serif 27)
    - `tabCompact` (sans 12, uppercase, letterSpacing 2.2), `tabCompactSelected` (sansMedium)
    - `rowTitle` (serif 26, lineHeight 29), `rowMeta` (sans 13, lineHeight 19)
    - `timelineTitle` (serif 34, lineHeight 37), `timelineTitleNarrow` (serif 25, lineHeight 28)
    - `timelineDate` (sans 12, uppercase, letterSpacing 1.7)
    - `timelineOverview` (sans 15, lineHeight 25)
    - `creditName` (serif 21, lineHeight 24), `creditRoles` (sans 14, lineHeight 20)
    - `pill` (sansMedium 13)
    - `input` (sans 17), `hint` (sans 15, lineHeight 23)
  - No `fontWeight` anywhere in `type`.

- [ ] **Step 1: Write the failing tests** in `_layout.test.tsx`. Mock `expo-font`'s `useFonts`, plus `expo-router`, `Providers` and `AppShell` as thin pass-throughs.
  - `useFonts` → `[false, null]`: the layout renders a `View` with `testID="font-gate"` and the theme background, and renders no `AppShell`.
  - `useFonts` → `[true, null]`: `AppShell` renders.
  - `useFonts` → `[false, new Error('x')]`: `AppShell` still renders (system-font fallback).
  - A `typography` test (it can live in the same file or in `typography.test.ts`): every value in `type` has a `fontFamily` from `fonts` and no `fontWeight`.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement `typography.ts`, and gate `Layout` on `const [loaded, error] = useFonts(fontSources)`.** Render `<View testID="font-gate" style={{ flex: 1, backgroundColor: colors.background }} />` until `loaded || error`.
- [ ] **Step 4: Run `npm --prefix frontend test` and `npm --prefix frontend run typecheck`.** Both pass. If other suites now hit `expo-font`, mock it once in `jest.setup.js`, with `useFonts` returning `[true, null]`.
- [ ] **Step 5: Commit:** `feat(web): bundle Instrument Serif and Inter`

### Task 3: Logo and navigation

**Files:**
- Create: `frontend/src/adapters/inbound/ui/Logo.tsx`
- Create: `frontend/src/adapters/inbound/ui/SelectionMark.tsx`
- Modify: `frontend/src/adapters/inbound/ui/AppShell.tsx`
- Tests: `Logo.test.tsx`, `SelectionMark.test.tsx` and `AppShell.test.tsx` (extend)

**Interfaces:**
- Produces:
  - `Logo({ narrow }: { narrow: boolean })`. It renders `type.logo` / `type.logoNarrow` in `colors.text`, plus a gold copy of the same word inside a clipping `View` (`overflow: 'hidden'`, `testID="logo-accent"`, hidden from accessibility with `aria-hidden`, `accessibilityElementsHidden` and `importantForAccessibility="no-hide-descendants"`). The clip box is given as fractions of the font size, so both sizes share one set of constants. Tune them visually in Task 8; the starting point, measured in the mockup, is: left ≈ 1.92 em from the word's start, width ≈ 0.42 em, height ≈ 0.45 em from the top of the line box. The box must cover the accent and none of the e's bowl or the i's dot.
  - `SelectionMark({ width, placement }: { width: 12 | 16 | 22; placement: 'below' | 'left' })`. A 2 px tall, rounded (`borderRadius: 1`) bar in `colors.accent`, `testID="selection-mark"`, `aria-hidden`.
- Consumes: `type` and `fonts` (Task 2), `colors.accent` (Task 1).

- [ ] **Step 1: Write the failing tests.**
  - `Logo`: exactly one accessible text node reads "Lumière" (`getAllByText('Lumière', { includeHiddenElements: false })` has length 1). `logo-accent` exists and is hidden from accessibility. Its inner text's `color` is `accent` and its `fontFamily` is `fonts.serifItalic`.
  - `SelectionMark`: `width: 22` and `placement: 'below'` give a flattened style with `width` 22, `height` 2 and `backgroundColor` equal to `accent`.
  - `AppShell` (extend the existing test): the current link (Timeline) contains a `selection-mark` and its text uses `fonts.sansMedium`. Other links have no mark and use `fonts.sans` in `colors.muted`. On a narrow window (mock `useNarrowLayout` → true) the mark has `placement: 'below'` and width 12; otherwise it has `placement: 'left'` and width 12. The current link no longer has a background colour.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.** In `AppShell`, replace the brand `Text` with `<Logo narrow={narrow} />`. Keep the rest of the existing assertions passing: `getByText('Lumière')` still finds exactly one accessible node. Use the `navLink` type, a left padding that leaves room for the 12 px dash, and remove the `current` background.
- [ ] **Step 4: Run `npm --prefix frontend test`.** Everything passes.
- [ ] **Step 5: Commit:** `feat(web): gold-accent logo and quiet navigation`

### Task 4: Tabs

**Files:**
- Modify: `frontend/src/adapters/inbound/ui/TabBar.tsx`, `SearchTabs.tsx`, `WatchlistTabs.tsx`
- Tests: `TabBar.test.tsx`, `WatchlistTabs.test.tsx`, `SearchTabs.test.tsx` (extend)

**Interfaces:**
- Consumes: `SelectionMark` (Task 3), `type.tabLarge`, `type.tabLargeNarrow`, `type.tabCompact` and `type.tabCompactSelected`.
- Changes: `TabBarProps.fontSize` stays, but it now overrides the serif size. `WatchlistTabs` keeps `SMALLER_BELOW = 360`, with `SMALLER_FONT_SIZE` re-measured so three serif tabs fit at 320 px. Start at 27 and drop to 24 if the Task 8 check overflows.

- [ ] **Step 1: Write the failing tests.**
  - Large tabs: the selected tab contains a `selection-mark` of width 22; unselected tabs contain none. The selected label is `colors.heading` and the others are `colors.muted`, all in `fonts.serif`. The tab no longer has a `borderBottomWidth`.
  - Compact tabs: the selected one has a mark of width 16, `fonts.sansMedium` and `textTransform: 'uppercase'`.
  - Every tab keeps `minHeight` ≥ 44.
  - A focused tab (fire `focus` with web `:focus-visible` mocked as the existing tests do) has an outline in `colors.focus`.
  - `SearchTabs` at width 320 uses `type.tabLargeNarrow`; at 1024 it uses `type.tabLarge`. `WatchlistTabs` below 360 passes `SMALLER_FONT_SIZE`.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.** Draw the mark about 12 px below a large label and about 8 px below a compact one. Keep every ARIA and keyboard behaviour exactly as it is; the existing keyboard tests must stay untouched and passing.
- [ ] **Step 4: Run `npm --prefix frontend test`.** Everything passes.
- [ ] **Step 5: Commit:** `feat(web): serif tabs with a gold selection line`

### Task 5: Pills, done states and the details modal's chrome

**Files:**
- Create: `frontend/src/adapters/inbound/ui/Pill.tsx`
- Modify: `RevealActionRow.tsx`, `PersonActionList.tsx`, `MovieSearchResults.tsx`, `WatchlistScreen.tsx`, `FollowingScreen.tsx` (if it builds actions) and `MovieDetailsModal.tsx`
- Tests: `Pill.test.tsx`, plus updates to `RevealActionRow.test.tsx`, `MovieSearchResults.test.tsx`, `WatchlistScreen.test.tsx`, `MovieDetailsModal.test.tsx`, `FollowingScreen.test.tsx` and `SuggestedPanel.test.tsx`
- e2e: `e2e/tests/save-movies.spec.ts`, `movie-suggestions.spec.ts`, `search-movie-note.spec.ts`, `timeline-movie-details.spec.ts`, `watchlist.spec.ts` and `follow-people.spec.ts`

**Interfaces:**
- Produces:
  - `type PillTone = 'primary' | 'secondary' | 'done'`.
  - `RevealAction` becomes `{ kind: 'button'; label: string; tone: PillTone; onActivate(): void } | { kind: 'status'; label: string }`. Labels carry **no** check mark. The ✓ is added by the renderer for `tone: 'done'` and for `kind: 'status'`.
  - `usePillStyles(): { hit: ViewStyle; pill(tone: PillTone): ViewStyle; label(tone: PillTone): TextStyle; status: ViewStyle; statusLabel: TextStyle; focused: ViewStyle }`.
  - `PillLabel({ label, tone }: { label: string; tone: PillTone | 'status' })`. It renders the label, plus, for `done` and `status`, a trailing `Text` " ✓" in `colors.accent`.
  - `accessibleName(label: string, tone: PillTone | 'status'): string` → `label + ' ✓'` for `done` and `status`, otherwise `label`.
- Values:
  - The hit area is a `Pressable` with `minHeight: 44` and `justifyContent: 'center'`; the visible pill is an inner `View`.
  - The pill is `borderRadius: 999`, `paddingVertical: 7`, `paddingHorizontal: 15`, `borderWidth: 1`.
  - `primary` has `backgroundColor` and `borderColor` of `colors.text`, with its label in `colors.background`. `secondary` and `done` are transparent with `borderColor: colors.text` and the label in `colors.text`.
  - The status is plain `type.pill` in `colors.muted` with no border and `paddingVertical: 7`.
  - Focus is `borderColor: colors.focus` and `borderWidth: 2` on the pill; on a status, a 2 px `colors.focus` outline with radius 999.
- Tone per call site (owner decision):
  - `PersonActionList`: Follow + → primary, Unfollow → secondary, Following → status.
  - `MovieSearchResults`: Add + → primary, Seen? → primary; Added → status; seen → status labelled `Seen`.
  - `WatchlistScreen`: Remove → secondary; `movie.seen ? { label: 'Seen', tone: 'done' } : { label: 'Seen?', tone: 'primary' }`.
  - `MovieDetailsModal`: unsaved → Add + (primary) and Seen? (primary); saved → Added (done) and then `entry.seen ? Seen (done) : Seen? (primary)`.
- Modal chrome: card `borderRadius: 6` with `boxShadow: '0 24px 70px rgba(0, 0, 0, 0.35)'`, and backdrop `rgba(20, 17, 15, 0.45)`. The strip is unchanged.

- [ ] **Step 1: Write the failing tests.**
  - `Pill`: `accessibleName('Seen', 'done') === 'Seen ✓'` and `accessibleName('Seen?', 'primary') === 'Seen?'`. `PillLabel` with tone `status` renders a ✓ whose colour is `accent`. The `primary` pill's flattened `backgroundColor` is `colors.text`; the `done` pill's is transparent with a border. `hit.minHeight` is 44.
  - `MovieDetailsModal` (update the existing expectations): when saved, buttons are named `Added ✓` and `Seen?`; when saved and seen, `Added ✓` and `Seen ✓`. Both are `accessibilityRole="button"` and have a border. No element's text contains `✔`.
  - `WatchlistScreen` Seen tab: the button is named `Seen ✓` and pressing it calls `setSeen(movie, false)`.
  - `MovieSearchResults` / `SuggestedPanel`: statuses read `Added ✓` and `Seen ✓`, have role `status` and no `borderWidth`.
  - `RevealActionRow`: a keyboard-focused status gets the focus outline (Review Focus 3).
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement `Pill.tsx`, then move `RevealActionRow` and the modal's actions onto it.** Every Pressable keeps its existing refs, focus handlers and pointer handlers. Use `accessibleName(...)` for `accessibilityLabel`. Apply the modal chrome values above.
- [ ] **Step 4: Update the e2e specs.**
  - Replace every `'Seen ✔'` with `'Seen ✓'` and every status `'Added'` with `'Added ✓'`.
  - Modal and Watchlist button names become `Added ✓` and `Seen ✓`.
  - In `follow-people.spec.ts:90` and `:98`, drop the status `border-color` assertions (statuses have no border now) and keep the opacity assertions.
- [ ] **Step 5: Run `npm --prefix frontend test`, then `make test-e2e`.** Both pass.
- [ ] **Step 6: Commit:** `feat(web): pill actions with gold-checked done states`

### Task 6: Rows

**Files:**
- Modify: `PersonRow.tsx`, `MovieSearchRow.tsx`, `MovieRow.tsx`, `CreditRow.tsx`, `PersonAvatar.tsx`, `EmptyListHint.tsx` and `TimelineList.tsx` (the hint inset only, if needed)
- Tests: `MovieRow.test.tsx`, `MovieSearchRow.test.tsx`, `PersonAvatar.test.tsx` and `MovieDetailsModal.test.tsx` (extend), plus a new `CreditRow.test.tsx`

**Interfaces:**
- Changes: `CREDIT_ROW_HEIGHT = AVATAR_SIZE + 2 * ROW_PADDING + 1` (the divider). The modal's height maths keeps reading this constant.
- Values:
  - Every row draws its own `borderBottomWidth: StyleSheet.hairlineWidth` (1 on web) in `colors.divider`.
  - Names and titles use `type.rowTitle` (people and search rows) or `type.timelineTitle` / `type.timelineTitleNarrow` (the Timeline, narrow below `NARROW_LAYOUT_WIDTH`). Metadata uses `type.rowMeta`, dates `type.timelineDate`, overviews `type.timelineOverview`, and credits `type.creditName` / `type.creditRoles`.
  - Timeline rows get `paddingVertical: 26` and a `gap: 28`.
  - Poster `borderRadius: 2`.
  - A loaded avatar photo gets `borderWidth: 1` in `colors.avatarBorder`, and no tint or filter.
  - `EmptyListHint` uses `type.hint` and keeps `colors.emptyHint`.

- [ ] **Step 1: Write the failing tests.**
  - Each row type's flattened container style has a bottom border in `colors.divider`, and its title has `fontFamily: fonts.serif`.
  - `MovieRow` at width 375 uses the `timelineTitleNarrow` size, and at 1024 the `timelineTitle` size.
  - `CREDIT_ROW_HEIGHT === 64 + 20 + 1`.
  - On a 1000 px tall window, the modal card's height is `48 + 56 + 16 + 3.6 * 85 + 76` (= 502). The chrome is unchanged, and the 3.6 rows now count the divider, so a cut-off row still shows (Review Focus 4).
  - `PersonAvatar`'s photo style has no `filter` and `tintColor`, and has a 1 px `avatarBorder` border.
  - A `MovieSearchRow` with a 200-character title still renders its action group absolutely positioned over the row (an existing behaviour, re-asserted under the new type).
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement the values above.**
- [ ] **Step 4: Run `npm --prefix frontend test`.** Everything passes.
- [ ] **Step 5: Commit:** `feat(web): serif rows with hairline dividers`

### Task 7: Fields, chips, examples and the remaining text

**Files:**
- Modify: `SearchPeopleScreen.tsx`, `SearchMoviesScreen.tsx`, `TimelineSearchField.tsx`, `ClearSearchButton.tsx` and `ExampleSearch.tsx` (style only, via its callers)
- Tests: `SearchPeopleScreen.test.tsx`, `SearchMoviesScreen.test.tsx` and `TimelineScreen.test.tsx` (extend)

**Interfaces:**
- Values:
  - **Cast & Crew and Movies fields:** no box and no radius, `borderBottomWidth: 1` in `colors.text`. When the input is focused, `borderBottomWidth: 2` in `colors.focus`, with 1 px less padding below so nothing shifts.
  - **Their search buttons:** transparent background, the icon in `colors.icon`, a gold ring only on keyboard focus.
  - **Inputs:** `type.input`.
  - **Chips:** `surface` background, `borderRadius: 999`, label in `type.hint` in `colors.secondary`.
  - **Examples:** `type.hint` in `colors.hint`.
  - **Timeline field:** keeps its rounded outline in `colors.border`, which turns gold on focus through the `focus` token. Its input uses `type.input` at size 16. Its search button keeps its filled `colors.button` circle, because collapsed it floats over posters.

- [ ] **Step 1: Write the failing tests.**
  - The Movies field container has no `borderWidth` around it and has `borderBottomWidth` 1; after focusing the input it has `borderBottomWidth` 2 in `accent`. The same holds for Cast & Crew.
  - The Movies search button has `backgroundColor` `'transparent'`. The "Pasted note" chip has `borderRadius` 999.
  - The Timeline field container keeps `borderWidth: 2`.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement the values above.** Keep the attach button, the chips, the × and their behaviour exactly as they are.
- [ ] **Step 4: Run `npm --prefix frontend test`.** Everything passes.
- [ ] **Step 5: Commit:** `feat(web): underline search fields and quiet chips`

### Task 8: Visual check and final gates

**Files:**
- Tune: the `Logo` clip constants and `WatchlistTabs` `SMALLER_FONT_SIZE`, if needed
- Output: screenshots in the session scratchpad only (not committed)

- [ ] **Step 1: Run the web app** (`make dev`, or `npm --prefix frontend run web` against a running backend). Capture screenshots in light and dark (Playwright `colorScheme`) at 1280 × 900, 375 × 812 and 320 × 640 of:
  - Search (Cast & Crew, with results and a hovered row)
  - Movies (with a pasted-note chip)
  - Timeline
  - the movie details modal (saved and unsaved)
  - Watchlist Saved, Seen and Suggested
  - Following
- [ ] **Step 2: Compare against the spec**, using the mockup at `.superpowers/brainstorm/52674-1797232738/content/theme-directions-v4.html` (Minimal) for feel. Check that:
  - the logo's accent alone is gold, at both sizes
  - nothing overflows sideways at 320 px (Review Focus 2)
  - long serif names don't collide with revealed pills
  - every keyboard-focused control shows gold focus
  - there's no white flash on a hard reload (Review Focus 1)
  - portraits and posters are in full colour

  Fix what's off in the owning file, then re-run that task's tests.
- [ ] **Step 3: Run `make lint`, `make test` and `make test-e2e`.** All pass.
- [ ] **Step 4: Commit any tuning:** `style(web): tune logo accent and narrow tabs`

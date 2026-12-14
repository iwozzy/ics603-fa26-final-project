# Cool Neutral Paper — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The light theme moves from warm paper to the owner's chosen B1 "Cool neutral" palette; dark mode and the gold accent stay as they are.

**Architecture:** All light colours live in the `light` object in `frontend/src/adapters/inbound/ui/theme.ts`; `frontend/public/index.html` repeats the light page background and `theme-color` so the page paints right before the bundle runs. Swap the values in both, then move every test that pins an old light colour.

**Tech Stack:** React Native + react-native-web (Expo), Jest with `@testing-library/react-native`, Playwright e2e.

**Spec:** `docs/superpowers/specs/2026-12-14-cool-neutral-paper-design.md`

## Global Constraints

- Light values, exactly (role: value):
  background `#f7f7f8` · surface `#ecedee` · text, heading `#1a1b1b` · body `#393a3b` · secondary `#565859` · muted, hint, icon, spinner `#666869` · emptyHint `#c4c6c7` · placeholder `#8b8d8f` · border, avatarBorder `#d0d1d3` · divider `#dfe0e2` · silhouette `#9a9c9d` · button `#e5e6e8` · accent, focus `#a97b26` (unchanged).
- The `dark` palette does not change.
- Existing contrast tests in `theme.test.ts` stay as they are and must pass: text roles ≥ 4.5:1, accent ≥ 3:1, placeholder ≥ 2.8:1, on background and on surface.

## Review Focus

1. **The browser's `theme-color` meta is out of step with the theme** (the address-bar tint on mobile stays cream). Nothing tests it today; Task 1 adds a test in `index-html.test.ts`.
2. **An old warm literal survives** somewhere the spec didn't list (an `rgb(...)` form in e2e, say), so a test pins the wrong colour or a screen keeps a beige edge. Task 1 ends with a search for every old light hex and its `rgb()` form.
3. **The e2e pill check** in `e2e/tests/unfollow-people.spec.ts:50` pins the old ink as `rgb(30, 26, 22)`; it must become `rgb(26, 27, 27)`, or the e2e suite fails after merge.
4. **Placeholder on surface sits close to its floor** (2.84 against 2.8). The existing contrast test covers it; don't loosen the threshold if a rounding change tips it over — adjust the colour and tell the owner.
5. **Dark mode drifts** because someone edits the wrong object. The existing `dark.background` check in `theme.test.ts` stays and covers it.

---

### Task 1: Cool neutral light palette

**Files:**
- Modify: `frontend/src/adapters/inbound/ui/theme.ts:4-27` (header comment and `light` values)
- Modify: `frontend/public/index.html:8` (light `theme-color`) and `:32` (light `background-color`)
- Modify: `frontend/src/adapters/inbound/ui/theme.test.ts:14,18,44-49`
- Modify: `frontend/src/adapters/inbound/ui/index-html.test.ts` (new `theme-color` test)
- Modify: `frontend/src/adapters/inbound/ui/ActionBackdrop.web.test.tsx:4-5`
- Modify: `frontend/src/adapters/inbound/ui/MovieDetailsModal.test.tsx:322`, `RevealActionRow.test.tsx:42`, `FollowingScreen.test.tsx:63` (`#1e1a16` → `#1a1b1b`)
- Modify: `e2e/tests/unfollow-people.spec.ts:50` (`rgb(30, 26, 22)` → `rgb(26, 27, 27)`)
- Modify: `docs/superpowers/specs/2026-12-13-minimal-gold-theme-design.md` (revision note)

**Interfaces:**
- Consumes: `light`, `dark`, `ThemeColors`, `contrastRatio` from `theme.ts` (unchanged API).
- Produces: nothing new; same roles, new light values.

- [ ] **Step 1: Write the failing tests**

In `theme.test.ts`, replace the palette test (lines 44-49):

```ts
test('cool neutral paper and warm black, with brass and champagne gold', () => {
  expect(light.background).toBe('#f7f7f8');
  expect(light.surface).toBe('#ecedee');
  expect(light.text).toBe('#1a1b1b');
  expect(dark.background).toBe('#131110');
  expect(light.accent).toBe('#a97b26');
  expect(dark.accent).toBe('#dcb062');
});
```

and in the `contrastRatio` tests use the new paper: `contrastRatio('#a97b26', '#f7f7f8')` is close to `3.54` (precision 1), and the symmetry test uses `'#f7f7f8'` in place of `'#faf7f1'`.

In `index-html.test.ts`, add:

```ts
test('the browser theme-color matches the page background in both schemes', () => {
  expect(html).toContain(`<meta name="theme-color" content="${light.background}" media="(prefers-color-scheme: light)" />`);
  expect(html).toContain(`<meta name="theme-color" content="${dark.background}" media="(prefers-color-scheme: dark)" />`);
});
```

In `ActionBackdrop.web.test.tsx`, `BACKGROUND = '#f7f7f8'`. In the three pill tests, `'#1e1a16'` becomes `'#1a1b1b'`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd frontend && npx jest src/adapters/inbound/ui/theme.test.ts src/adapters/inbound/ui/index-html.test.ts src/adapters/inbound/ui/ActionBackdrop.web.test.tsx src/adapters/inbound/ui/MovieDetailsModal.test.tsx src/adapters/inbound/ui/RevealActionRow.test.tsx src/adapters/inbound/ui/FollowingScreen.test.tsx`
Expected: FAIL on the palette test, the backdrop test and the three pill colour checks. The `contrastRatio` examples and the `index-html` tests pass already: the latter compare the page with `theme.ts`, so they fail only if Step 3 changes one side and not the other.

- [ ] **Step 3: Change the palette and the page**

In `theme.ts`, set every `light` role to the Global Constraints value; leave `dark` alone. Rewrite the header comment to say light mode is cool neutral paper with graphite ink, dark mode warm black, and one gold accent, keeping the sentence on where gold is used. In `index.html`, the light `theme-color` meta and the light `html, body` `background-color` become `#f7f7f8`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: the Step 2 command.
Expected: PASS, including every contrast test in `theme.test.ts`.

- [ ] **Step 5: Update the e2e pill check and sweep for leftovers**

Set `e2e/tests/unfollow-people.spec.ts:50` to `rgb(26, 27, 27)`. Then:

Run: `grep -rniE "faf7f1|f1ece3|1e1a16|3f3933|5e564d|6f665c|cdc4b8|958b80|d9d0c3|e6dfd4|a39a8f|ece5da|250, ?247, ?241|30, ?26, ?22" frontend/src frontend/public e2e --include=*.ts --include=*.tsx --include=*.html --include=*.css`
Expected: no output. Any hit pinning an old light colour moves to its B1 value.

- [ ] **Step 6: Note the revision in the earlier spec**

In `2026-12-13-minimal-gold-theme-design.md`, under the Colour heading, add one line: the light palette was revised to cool neutral paper by `2026-12-14-cool-neutral-paper-design.md`, and "no cool greys" now applies to dark mode only.

- [ ] **Step 7: Run the full frontend checks**

Run: `cd frontend && npm test && npm run typecheck && npm run lint`
Expected: all pass.

- [ ] **Step 8: Run the e2e pill check**

Run the `unfollow-people` spec the way the repo's Makefile or `e2e/` README runs e2e (it needs the app and backend up).
Expected: PASS. If the stack can't be started here, say so in the handoff instead of claiming it passed.

- [ ] **Step 9: Commit**

```bash
git add frontend/src/adapters/inbound/ui frontend/public/index.html e2e/tests/unfollow-people.spec.ts docs/superpowers/specs/2026-12-13-minimal-gold-theme-design.md
git commit -m "style(web): cool neutral paper for the light theme"
```

# Minimal gold theme — design

Status: approved by owner, 2026-12-13. Branch: `style/theme`.

## Intent

Lumière looks plain. The only real styling today is the poster-coloured strip in the Timeline movie details modal. The app is for movie fans who track films, and it should feel cinematic, warm, welcoming and elevated, even a little glamorous.

The owner compared three directions side by side across the whole app: a 90s/2000s pixel-art retro, a modern gradient look, and a minimal editorial look. They chose **Minimal with a gold accent** ("Screening Room"). Their reason: movie posters and people's portraits are a big part of the app, so the design should step back and let them carry the colour.

## Goals

- One coherent look across every screen: the logo, the sidebar and top-bar navigation, the large tabs, the compact CAST / CREW tabs, the search fields, every kind of row, the buttons and statuses, and the details modal.
- Warmth and elegance come from typography (a serif for names and titles), warm paper and warm-black backgrounds, and one gold accent used sparingly.
- Posters and portraits are the most colourful things on screen.
- Light and dark modes, following the device setting as today.
- One home for the look: changing the gold or a type size is a one-line edit.

## Non-goals

- No changes to behaviour, layout structure, copy, navigation, or which actions exist. This is a restyle.
- No changes to how actions are revealed (hover, keyboard focus, tap and tap again), the timeline's scrolling and loading, or the movie details modal's sizing logic beyond what the new type sizes require.
- No manual light/dark switch. No new screens. No new artwork beyond the logo treatment.

## Anti-goals

- **Competing with the posters and portraits.** No greyed-out portraits (the mockup greyed them until hover; the owner rejected that), no coloured backgrounds behind rows, no gradients other than the existing poster strip.
- **Gold everywhere.** Gold marks only selection, the logo's accent, the ✓ in statuses and keyboard focus. It is never a fill behind text or a large area.
- **Cold.** Pure white, pure black or cool greys anywhere in the app's own colours.
- **Losing legibility.** Text that falls below WCAG AA, or tap targets that shrink below 44 px because the pills look smaller.

## Constraints

- Expo / React Native app with RN Web. Every style must work on web and native. The existing `.web.tsx` split is available where a web-only effect is needed.
- Colours live in `frontend/src/adapters/inbound/ui/theme.ts` (`ThemeColors`, light and dark) and are read with `useTheme` / `useThemedStyles`. Keep that API.
- `frontend/public/index.html` hard-codes the page background and `theme-color` for light and dark, with a comment to keep them in sync with `theme.ts`. Update them.
- **Contrast:** body and secondary text at least 4.5:1 against the background *and* the surface it sits on. Gold marks and focus rings at least 3:1 (non-text contrast). The empty-list hints and placeholders keep their current, deliberately faint roles.
- **Touch targets:** every button and tab still has at least a 44 px hit area, even where the visible pill is shorter.
- Fonts must be bundled with the app, not fetched from Google at runtime.

## Approaches

1. **A shared style file that components read from (chosen).** Grow `theme.ts` (or a sibling module next to it) into the single home for the look: colours including gold, the two font families, a small type scale, the selection-line mark, the pill button styles and the row divider. Then move each component onto it. Shared pieces become shared components: the pill button and status (today written three times, in `RevealActionRow`, `MovieDetailsModal`'s actions, and statuses), the selection line (tabs and navigation), and the logo. About 15–20 files change, but later tweaks are one-line edits and screens can't drift.
2. **Restyle each component in place.** A smaller first change, but the same values get copied across a dozen files. That is how the app ended up with three button styles. *Not chosen.*
3. **A global web stylesheet.** Rejected: the app also targets native, and its styles are RN style objects, not CSS classes.

**Fonts (my call):** bundle Instrument Serif (regular and italic) and Inter (400, 500, 600) with Expo's font packages (`expo-font` with `@expo-google-fonts/instrument-serif` and `@expo-google-fonts/inter`).

**Logo (my call):** no platform can colour just the accent of one glyph in a text run. Stack two copies of "Lumière" in Instrument Serif Italic at the same position: the full word in ink, and on top an identical copy in gold, clipped by a `View` with `overflow: hidden` to the rectangle that holds only the è's accent. Because both copies use the same bundled font, they line up exactly on every platform. Only the ink copy is exposed to assistive technology; the gold copy is hidden. No SVG library and no image assets.

## The design

The visual reference is the "Minimal" option in the brainstorm mockup (`.superpowers/brainstorm/52674-1797232738/content/theme-directions-v4.html`, git-ignored). The values below are what was shown, with text colours adjusted for contrast. Where the mockup and this document disagree, this document wins.

### Colour

> Revised 2026-12-14: the light palette below was replaced with cool neutral paper by `2026-12-14-cool-neutral-paper-design.md`, and "no cool greys" now applies to dark mode only.

Every existing `ThemeColors` role stays, so components keep working while they move over. One role is added: `accent` (gold). Starting values; the builder may adjust them within the contrast constraint.

| Role | Light | Dark | Notes |
|---|---|---|---|
| background | `#faf7f1` warm paper | `#131110` warm black | also `index.html` and `theme-color` |
| surface | `#f1ece3` | `#1f1c19` | chips, poster and avatar placeholders |
| text, heading | `#1e1a16` | `#f3eee6` | |
| body | `#3f3933` | `#d3ccc2` | |
| secondary | `#5e564d` | `#b5ada2` | |
| muted | `#6f665c` | `#968d82` | the mockup's light `#857c72` fails AA |
| hint | ≈ muted, ≥ 4.5:1 | ≈ muted | |
| emptyHint | faint, as today | faint, as today | |
| placeholder | ≈ today's contrast | ≈ today's contrast | |
| border | `#d9d0c3` | `#3d3833` | |
| divider | `#e6dfd4` | `#2c2825` | hairlines between rows |
| avatarBorder, silhouette, button, icon, spinner | warm equivalents of today's | warm equivalents | no cool greys |
| **accent** (new) | `#a97b26` brass | `#dcb062` champagne | 3.5:1 and 9.4:1 on background |
| focus | = accent | = accent | |

### Type

- **Instrument Serif** (regular; italic only in the logo): the logo, large tab labels, movie titles, people's names (search rows, Following, credits).
- **Inter** (400 / 500 / 600): everything else, including navigation, metadata, overviews, buttons, fields, examples, hints, chips and compact tabs.
- Instrument Serif has a single weight. Don't fake bold. Emphasis comes from size and ink colour.

Sizes shown in the mockup (desktop / narrow):

| Element | Font | Size |
|---|---|---|
| Logo | Serif italic | 42 / 28 |
| Navigation link | Inter | 15 / 14; current link 500 weight in ink, others muted |
| Large tabs (Search, Watchlist) | Serif | 36 / 27 (keep the smaller size below 360 px on Watchlist, re-measured so three tabs fit at 320 px) |
| Compact tabs (CAST / CREW) | Inter, uppercase, letter-spacing ≈ 0.18 em | 12 |
| Person and movie row name or title | Serif | 26, line-height ≈ 1.1 |
| Row metadata | Inter, muted | 13 |
| Timeline title | Serif | 34 / 25 |
| Timeline date | Inter, uppercase, letter-spacing ≈ 0.14 em, muted | 12 |
| Timeline overview | Inter, body | 15, line-height ≈ 1.65 |
| Credit name / roles | Serif / Inter muted | 21 / 14 |
| Buttons and statuses | Inter 500 | 13 |

### Selection mark

A short gold line, 2 px thick with rounded ends, marks what is selected. It replaces the full-width underline under tabs and the filled background on the current navigation link.

- **Large tabs:** 22 px wide, centred under the label, about 12 px below it. Unselected labels are muted; the selected one is in ink.
- **Compact tabs:** 16 px wide, centred.
- **Sidebar navigation:** a 12 px dash to the left of the current link.
- **Top bar (narrow):** a 12 px line centred under the current link.

### Logo

"Lumière" in Instrument Serif Italic, ink coloured, with only the grave accent on the è in gold (see Approaches for how). No other mark.

### Rows

- 1 px `divider` lines between rows in every list: Cast & Crew results, Following, Movies results, Watchlist Saved, Seen and Suggested, the Timeline, and the modal's credits. Rows get a little more vertical space than today (Timeline: about 26 px top and bottom, 28 px between poster and text).
- Posters: corner radius 2 (today 4). Avatars stay circles, **in full colour**, with a hairline border.
- The action overlay on movie rows (`ActionBackdrop`) keeps fading into the page background. It follows the new background automatically.

### Buttons and statuses

All are Inter 13 / 500. Every pressable one keeps a 44 px hit area. There are four kinds, one per job (owner decision):

```
Do it (main action)     [ Follow + ]  [ Add + ]  [ Seen? ]   filled ink pill
Second choice           ( Remove )    ( Unfollow )           outlined pill
Done, press to undo     ( Added ✓ )   ( Seen ✓ )             outlined pill, gold ✓
Done, just a label        Following ✓   Added ✓   Seen ✓     plain muted text, gold ✓
```

- **Main action:** a fully rounded pill, ink background, background-coloured text, about 7 × 15 px padding. "Follow +", "Add +" and **"Seen?" wherever it appears** are main actions. "Seen?" counts as much as "Add +", so the pair "Add + / Seen?" is two filled pills, and so is "Seen?" next to "Added" or "Remove".
- **Second choice:** the same pill, outlined with a 1 px ink border on a transparent background. Used for "Remove" and "Unfollow".
- **Done, press to undo:** an outlined pill whose label ends with a gold ✓. Used where the done state is a button: "Added" and "Seen ✔" in the movie details modal, and "Seen ✔" on the Watchlist Seen tab.
- **Done, just a label:** plain muted text ending with a gold ✓, no border and no pill. Used where the action list marks it `kind: 'status'`: "Following", and "Added" / "Seen ✔" in search and Suggested results.
- **Owner decision:** the check goes at the end of every done state: "Following ✓", "Added ✓", "Seen ✓". Today's "Seen ✔" becomes "Seen ✓" (the lighter check, in gold) in visible text, accessible names and tests alike. Update the tests that look for "Seen ✔".
- One shared component (or a small family of them) serves row actions (`RevealActionRow`) and the modal's actions, so these four kinds look the same everywhere.

### Fields

- The Cast & Crew and Movies search fields lose their box: a single 1 px ink underline, no radius. On focus the underline turns gold and 2 px. The search button, attach button, chips and × keep their positions and behaviour, restyled quietly (no filled grey circle behind the search icon; the icon in `icon` colour, gold on keyboard focus).
- The Timeline storyline field keeps a thin rounded outline (`border`), because on phones it collapses to a floating button over the posters and an underline alone would disappear there. Focus turns the outline gold.
- The "Pasted note" and "Attached image" chips become `surface` pills.

### Movie details modal

- Corner radius 6 (today 16), a soft shadow, backdrop `rgba(20, 17, 15, 0.3)` (0.45 until 2026-12-14).
- The poster-colour strip stays as it is today: 48 px, fading out at the bottom.
- Compact CAST / CREW tabs as above. Credits use serif names and hairline dividers.
- Action buttons are pills, as above.

### Everything else

Example searches, empty-list hints, the Suggested wand, loading spinners, and keyboard focus rings (2 px gold) all use the new fonts and colours in their existing roles. Copy, placement and behaviour don't change.

## Left to the builder

- The exact token module shape (for example `theme.ts` exporting `colors`, `fonts`, `type`, `marks`), and how weight maps to font family on native, where each Inter weight is its own family name.
- The logo's clip rectangle at both sizes. Fractions of the font size are fine, since the font is bundled.
- How the app waits for fonts before first render (Expo's `useFonts` in `_layout.tsx`, rendering the background colour until ready), and mocking `expo-font` in Jest.
- Keeping `CREDIT_ROW_HEIGHT` and the modal's height maths correct once rows gain a divider and new type sizes.
- Updating tests that assert old styles. For example, `e2e/tests/follow-people.spec.ts` checks the status border colour `rgb(195, 199, 204)`, and statuses no longer have a border.
- Small spacing and size adjustments where real content differs from the mockup.

# Cool neutral paper for the light theme

Status: approved by owner, 2026-12-14. Branch: `style/theme`.

**Intent:** the minimal gold theme's light mode reads too warm. The owner likes the rest of the theme but wants the paper more neutral, a little more muted and cooler. They compared five papers in the browser (today's warm paper, Linen, Neutral, Mist, Stone), then two blends between Neutral and Mist, and picked **B1, Cool neutral**: a third of the way from Neutral to Mist.

**Scope:** the light palette only. This revises the minimal gold theme spec (`2026-12-13-minimal-gold-theme-design.md`): its light colours change, and its "no cool greys" rule now holds for dark mode only.

**Goals:**
- Every light `ThemeColors` role moves to its B1 value (table below). The greys keep today's lightness order, so text stays as easy or as hard to read as it is now.
- The page background and `theme-color` in `frontend/public/index.html` match the new background.
- The existing contrast tests still pass: text roles at 4.5:1 or more and the accent at 3:1 or more on background and surface, and the placeholder at 2.8:1 or more.

**Non-goals:** the dark theme, the gold accent and focus colour, the fonts, the layout.

**Anti-goals:** warm beige borders, chips or dividers left on cool paper, which looks muddy; a blue cast strong enough to read as "blue" rather than neutral.

**Approaches:**
- **Replace the light values in `theme.ts` (chosen).** It's one palette, chosen once, and the file already holds every colour.
- *Rejected:* changing only `background`. The tint shows mostly in surfaces, chips, borders and dividers, and leaving those warm clashes with the cooler paper.
- *Rejected:* generating the palette in code from a warmth setting. That adds machinery for a choice that's now made.

**Design:** B1 comes from today's palette in OKLCH. Each colour keeps its lightness, takes hue 250 (blue-grey) and keeps 0.15 of its chroma. The background was then rounded by hand between Neutral and Mist. Values, all from the approved mockup:

| Role | Today | B1 |
|---|---|---|
| background | `#faf7f1` | `#f7f7f8` |
| surface | `#f1ece3` | `#ecedee` |
| text, heading | `#1e1a16` | `#1a1b1b` |
| body | `#3f3933` | `#393a3b` |
| secondary | `#5e564d` | `#565859` |
| muted, hint, icon, spinner | `#6f665c` | `#666869` |
| emptyHint | `#cdc4b8` | `#c4c6c7` |
| placeholder | `#958b80` | `#8b8d8f` |
| border, avatarBorder | `#d9d0c3` | `#d0d1d3` |
| divider | `#e6dfd4` | `#dfe0e2` |
| silhouette | `#a39a8f` | `#9a9c9d` |
| button | `#ece5da` | `#e5e6e8` |
| accent, focus | `#a97b26` | unchanged |

- `theme.ts`: new light values; the header comment changes from "Warm paper and warm black" to describe a cool neutral light mode beside a warm black dark mode.
- `index.html`: light `theme-color` and light `background-color` become `#f7f7f8`.
- Tests that pin today's light colours change to the new ones: `theme.test.ts` (the palette check and the `contrastRatio` example), `ActionBackdrop.web.test.tsx` (background), and the pill ink checks in `MovieDetailsModal.test.tsx`, `RevealActionRow.test.tsx` and `FollowingScreen.test.tsx` (`#1e1a16` becomes `#1a1b1b`). The builder should search for any other literal that pins a light value.
- Minimal gold theme spec: add a note that the light palette was revised by this spec.

**Left to the builder:** the exact wording of comments and test names.

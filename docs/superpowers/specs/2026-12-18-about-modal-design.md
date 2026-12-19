# About Modal Design

Date: 2026-12-18

## Intent

Give credit where it is due: Lumiere uses the TMDB API, and TMDB's terms ask for a
notice and their logo. A small About dialog holds that credit now and can carry other
information later.

## Goals

- Pressing or clicking the Lumière wordmark opens an About dialog.
- The dialog shows a small TMDB logo and, verbatim:
  "This product uses the TMDB API but is not endorsed or certified by TMDB."
- It dismisses like the timeline movie details modal: backdrop press or Escape/back,
  no close button.

## Non-goals and anti-goals

- No visual change to the app. The wordmark looks exactly as it does now: no focus
  ring, no pointer cursor on hover, no hover or pressed styling.
- The wordmark is not reachable by keyboard (Tab skips it).
- No new navigation entry or route.

## Constraints

- Only the web export ships; the frontend has no SVG library and no bundled images yet.
- TMDB asks that its logo be less prominent than the app's own branding.
- Frontend boundaries: the dialog lives in `frontend/src/adapters/inbound/ui/`.

## Approaches

How the wordmark takes a press:

1. **`Pressable` with `focusable={false}` and the default cursor (chosen).** The standard
   press primitive, handling mouse, touch and pen; focus is switched off by a supported
   prop rather than worked around. Renders identically to the plain wordmark.
2. `onPress` on the wordmark `Text`. On web this makes the text focusable and gives it a
   pointer cursor, both of which would have to be undone; more fragile.
3. Raw responder or click handlers on the container. Avoids a pressable entirely but
   hand-rolls what `Pressable` already gives, for no benefit.

How the logo renders: bundle the SVG as an image asset shown with React Native's
`Image` (chosen), rather than adding `react-native-svg` for one logo.

## Decided design

- **Wordmark:** `Logo` in `AppShell` is wrapped in a `Pressable` with `focusable={false}`,
  the default cursor, and no focus or pressed styling. Pressing it opens the dialog.
  On web, react-native-web's `Pressable` ignores `focusable` and always sets
  `tabIndex=0`, and it forces `cursor: pointer`; so the wrapper also takes
  `tabIndex={-1}` and the style `cursor: 'auto'`, plus `outlineWidth: 0` so a click
  never draws a ring, and `alignSelf: 'flex-start'` so the press area is only the word.
- **`AboutModal`:** same `Modal` (transparent, fade), overlay, dimmed backdrop
  `Pressable` and card styling as `MovieDetailsModal`; dismissed by the backdrop or
  `onRequestClose`. Card about 320 px wide (capped to the window, as the details modal
  is), height fitting its content. Contents: the TMDB logo about 16 px tall, then the
  notice text in the muted body style.
- **Asset:** `frontend/src/adapters/inbound/ui/assets/tmdb-logo.svg`, copied from
  `docs/samples/api/tmdb/tmdb-logo.svg`, loaded with `require(...)`. (Amended from
  `frontend/assets/`: the ESLint boundaries rules check every UI dependency against the
  known `src/` elements, and TypeScript has no module declaration for `.svg` imports. A
  probe confirmed `require` from inside the UI folder passes both ESLint and `tsc`, while
  `import` fails `tsc`.)
- **Tests (Jest):** pressing the wordmark opens the dialog; the backdrop closes it; the
  notice text is exact.
- **Browser check:** Tab skips the wordmark, clicking it shows no outline, and the cursor
  does not change on hover.

## Left to the builder

- The dialog's accessible label, padding and spacing, within the existing theme.
- Whether to share the overlay/backdrop/card styles with `MovieDetailsModal` or keep a
  small copy.

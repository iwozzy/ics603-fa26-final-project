# UI polish batch — design

Status: approved by owner, 2026-12-13. Branch: `style/ui-polish`, one commit per item.

## Intent

Wrap up a list of small UI tweaks before moving on: higher guest limits, clearer Search copy, faster ways to start and clear a search, quiet empty states, movie rows that use the full width, and a tidy chip for pasted notes.

**Non-goals:** changing how the Timeline or people rows look, changing how actions are revealed (hover, keyboard focus or first tap), showing a preview of pasted text, and adding a placeholder to the Watchlist Suggested sub-tab.

**Anti-goals:** examples that look different, since they are meant to be secretly tappable; text typed into the field that turns into a chip; and placeholders that flash while data is loading.

## Changes

1. **Limits: 50 following, 100 watchlist.** Change `GUEST_FOLLOW_LIMIT` and `GUEST_WATCHLIST_LIMIT` in the backend. The response schemas fix the limits as `Literal[3]`, `Literal[10]` and `max_length`, so update those, re-export `openapi.json`, regenerate the frontend client (`types.gen.ts`, `zod.gen.ts`), and update the tests, fakes and architecture docs that say 3 or 10 (`save-movies.md` says "more than ten"). There is no database constraint.
2. **Movies field placeholder:** "Search for movies to add".
3. **Movies example:** "Type a movie title" becomes "The Breakfast Club".
4. **Cast & Crew example:** "Timothée Chalamet (Actor)" becomes "Angelina LookingGlass (Actress)".
5. **Tappable Cast & Crew examples:** tapping or clicking any of the three fills the field with the name only (the parenthetical is dropped) and submits. Their look does not change. While a search is running they do nothing.
6. **Tappable Movies example:** "The Breakfast Club" fills the field and submits, and does nothing while a search is running. The other two Movies examples ("Paste your movie list note", "Attach a photo…") stay plain text.
7. **Empty placeholders** in faint, muted text (`colors.hint`):
   - Timeline: "A timeline of movies from the cast & crew you follow"
   - Following: "A list of cast & crew you follow"
   - Watchlist Saved: "A list of movies you've saved"
   - Watchlist Seen: "A list of movies you've marked as seen"

   Each one shows only once the list has loaded and is empty, never while it is loading or unknown (`confirmed === null` or the Timeline still loading). On Timeline, show it only when no storyline search is active, so a search with no matches stays blank as it is today.
8. **× clear button on both Search fields** (Cast & Crew and Movies). It looks and behaves like the Timeline storyline field's ×: it appears only when there is something to clear, clears the field and puts focus back in it. On Movies it also removes a chip. Clearing everything returns to the examples, as deleting the text does today.
9. **Action buttons over movie rows.** In `MovieSearchRow`, which draws Search Movies, Watchlist Saved and Seen, and the Suggested sub-tab, the action group stops reserving a column. It is positioned absolutely at the right edge of the row and vertically centered, so the movie details use the full width. Behind the group, the row's content fades into the page background over about 48 px, then the background is solid under the buttons (mockup option A). Reveal behavior is unchanged: when hidden, the group, including its fade, is invisible and lets presses through. `MovieRow` (Timeline) and `PersonRow` do not change.
10. **"Pasted note" chip** on Search Movies. It behaves exactly like the "Attached image" chip:
    - **Trigger:** a paste whose trimmed text is longer than `NOTE_QUERY_THRESHOLD` (30 code points). A shorter paste inserts text normally. Typed text never becomes a chip; a long typed query still searches as a note, as it does today.
    - The chip holds only the pasted text. It clears any typed draft and replaces an image chip. There is only ever one chip.
    - It looks like the image chip, but reads "Pasted note" and has a small document glyph.
    - With the chip present, you can still type, but the note is what gets searched, just as the photo wins today. Submitting runs the existing note search on the pasted text.
    - Backspace at the start of the field, or Delete when it is empty, removes the chip. Attaching an image replaces the note chip.

## Approaches (decided)

- **Fade:** a web-only CSS gradient behind the action group, with a solid-background fallback on native. This follows the existing `ThemedStrip.tsx` / `ThemedStrip.web.tsx` split. *Rejected:* React Native's experimental built-in gradient style, which is a single path but experimental and used nowhere else in the app.
- **Paste detection:** the browser `paste` event on the Movies input, which reads the clipboard text. Native gets no chip, because React Native's text field has no paste event, so a long paste there stays text and still searches as a note. *Rejected:* inferring a paste from a sudden jump in the text length, which can't tell a paste from autocomplete or drag-and-drop.
- **Shipping:** one branch with a commit per item, and the limit change in its own commit because it touches the API contract. *Rejected:* separate backend and UI branches, which would mean two reviews for a small batch.

## Calls I made (owner can override)

- Tappable examples keep their exact look: no pointer cursor, no hover style, and they are not added to the keyboard tab order. They are a shortcut; the field stays the main path.
- **Owner decision:** tapping an example while a search is running does nothing, so a stray tap can't replace the search. The examples are there for delightful discovery, not as a second way to search.
- Placeholders sit where the first row would be, at the size of the existing "Example searches" hint. **Owner decision (after build):** they are centred, fainter than that hint, and debossed (a thin shadow along the top edge of each letter).
- **Owner decision (after build):** on the Cast & Crew and Movies fields, the × sits 12 px further from the search icon.
- On the Movies tab, the × also removes a chip, not just the text.
- `.superpowers/` (visual companion mockups) is added to `.gitignore`.
- Once the Timeline placeholder has shown, it stays through tab-return reloads instead of flickering. A failed first load stays blank.
- The e2e cap tests are kept, at 50 and 100, filling the lists through the API.
- **Owner decision:** a pasted note keeps its line breaks. The chip sends the clipboard text as written, while the single-line field would flatten it.

## Left to the builder

The exact document glyph, which can be built from Views like the existing image glyph; the fade's exact width; how to wire the paste listener on RN Web; and test placement, following the existing per-component test files.

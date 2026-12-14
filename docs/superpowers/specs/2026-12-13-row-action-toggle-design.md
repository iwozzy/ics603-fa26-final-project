# Tap a row again to hide its actions

**Intent:** on touch screens, tapping a row reveals its action buttons, but the only way to hide them is to tap somewhere else. A second tap on the same row should hide them, so a tap on a row works as a toggle.

**Scope:** every row whose actions reveal on tap, on web and native. That covers movie rows (Search Movies, Watchlist Saved, Seen and Suggested) and people rows (Cast & Crew search, Following). This replaces the UI-polish spec's non-goal "changing how actions are revealed" for this one behavior.

**Goals:**
- A tap on the selected row, anywhere except one of its actions, hides its actions.
- A tap on a revealed button still activates it, and the actions stay shown, as they do today.
- Everything else is unchanged: a tap elsewhere hides them, only one row is open at a time, a first tap on a hidden button only reveals the actions, and hover and keyboard reveal are not affected.

**Anti-goals:** a scroll or drag that starts on the selected row hides its actions; a tap on a button both activates it and hides the group.

**Approaches:**
- **Toggle in `RevealActionList` (chosen).** When a row reports a tap, the list clears the selection if that row is already selected, and selects it otherwise. On web, the row doesn't report a tap that landed on one of its actions. On native, an inner button's press never reaches the row's `Pressable`.
- *Rejected:* hiding the actions in the list's document `pointerdown` listener. That listener fires when the finger touches down, before a tap can be told apart from a drag, so a scroll would hide the actions. The row's existing select-on-lift logic would then show them again.
- *Rejected:* keeping the shown/hidden state in each row. The list already owns the one-open-row rule and tap-outside dismissal, so splitting the state between list and rows would create two sources of truth that could disagree.

**Design:**
- `RevealActionList`: `onTouchSelect(id)` clears the selection when `selected === id`, and sets it otherwise.
- `RevealActionRow` (web): in `onPointerUp`, skip `onTouchSelect` when the event target is inside one of the row's actions (a button or a status). The existing 10 px movement threshold still decides what counts as a tap.
- Native: no row change. The toggle comes from the list.

**Calls I made (owner can override):**
- A tap on a revealed *status* ("Added", "Seen ✔", "Following") doesn't hide the actions, because statuses look like buttons.
- A tap on the fade between the row text and the buttons counts as a tap on the row, so it hides the actions. On web the fade already passes taps through to the row.

**Tests:** component tests in `RevealActionRow.test.tsx` and `SearchResults.test.tsx` (or the movie results test) for these cases: a second tap hides the actions; a tap on a button activates it and keeps the actions shown; a tap on a status keeps them shown; a drag across the selected row keeps them shown. No end-to-end test, because the e2e suite doesn't emulate touch.

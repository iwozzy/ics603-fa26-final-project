# Lumière presentation example

Open `index.html` directly in a browser. It is a standalone, offline HTML deck; there are no dependencies, external fonts, API calls, or app changes.

On macOS, from the repository root:

```sh
open docs/presentation/index.html
```

Only slides and a slim progress bar appear while presenting. Use **← / →**, **↑ / ↓**, or **Space** to navigate, **Home / End** to jump, and scroll down/up (or swipe vertically on touchscreens) for next/previous. Continued scrolling advances one slide at most every 260 ms; reversing direction responds immediately. Small trackpad deltas accumulate to a 24-pixel threshold. The hidden **O** shortcut opens the slide overview; **O** or **Esc** closes it. Scrolling in the overview scrolls the grid. The slide number is preserved in the URL hash. Browser print supports printing all slides; choose landscape, background graphics, and fit to page in the print dialog.

Eleven light-theme slides follow the talk: introduction, example workflow, technology stack, hexagonal architecture, photo-import request sequence, Pydantic AI responsibilities, app demo, database profiling challenge, Pydantic Evals demo, accounts as future work, and thank you. The sample movie rows and title-list example are illustrative. The challenge follows the December 11 profile round-trip design; its figures describe the development database link and unused per-movie embedding payload.

The deck follows the production Cloud Run configuration in the root README and the implementation in:

- `docs/architecture/movie-suggestions.md`
- `docs/architecture/search-movies.md`
- `backend/src/lumiere/application/use_cases/suggest_movies.py`
- `backend/src/lumiere/adapters/outbound/clients/llm_titles/extractor.py`
- `docs/superpowers/specs/2026-12-11-profile-round-trips-design.md`
- `frontend/src/application/ports/`
- `backend/src/lumiere/application/ports/`
- `backend/evals/experiments/movie_title_text_extraction_prompted_vs_tool.py`
- `backend/evals/README.md`

The evaluation slide describes the existing experiment; it includes no invented results. Switch to your prepared evaluation report or a live run yourself. The presentation never invokes providers. Account behavior is explicitly proposed future work.

To customize, edit the slide sections and CSS in `index.html`. Folios, overview entries, and navigation totals are calculated automatically. The HTML also includes static folios for printing without JavaScript; update those when adding slides.

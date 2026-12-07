# F008: Movie title photo extraction in movie search

Date: 2026-12-06

Status: Approved by the project owner on 2026-12-06. The owner selected approach A, the 15 MB silent limit, backend-only telemetry, the 60 s upload limit with a 45 s search clock starting after the upload, a 30 s photo agent timeout, the `SearchMovieExtract` rename, and "Attach image" on the starting screen only, with attaching never cancelling a running search. Calls marked "design call" were made during design and are open to correction.

## Intent

Let a user attach one photo to a Movies search, such as a shot of their DVD shelf ([sample](../../samples/input/search-photo-6-dvd-public.jpg)) or a screenshot of a streaming watchlist. The app extracts the movie titles, checks them against TMDB, and shows the movies it found as standard rows with **Add +** and **Seen?** ([input wireframe](../../samples/wireframes/F008-search-movie-title-photo-extraction.png), [output wireframe](../../samples/wireframes/F008-search-movie-title-photo-extraction-output.png)).

F008 is the photo version of F007's pasted-note search ([F007 design](2026-12-04-F007-search-movie-title-text-extraction-design.md), [validated titles](2026-12-04-F007-validated-note-titles-design.md), [architecture](../../architecture/search-movies.md#pasted-notes)). It is the next step toward a quick way to bring an existing collection into Lumière. Reuse what F007 built and add only what a photo needs: an attachment in the composer, a multipart upload, and a second LLM agent with its own model and instructions.

## Goals

- On the Movies tab, an **Attach image** control opens the platform's own image picker (photo library, files, or camera, depending on the device and browser), limited to one image.
- The chosen image appears as an **Attached image** chip inside the search composer. Submitting while the chip is present runs a photo search.
- The photo search extracts titles with a photo agent, then follows the note flow unchanged: validate the first seven against TMDB, de-duplicate, persist, and render standard rows.
- Backend telemetry records the image size, the image format, and how long the upload took.

## Non-goals

- Customized picker UI, an image preview or thumbnail, cropping, or multiple images.
- Shrinking, re-encoding, or converting images on the device or the server. This may come later.
- Storing the uploaded image anywhere, or caching photo results.
- Frontend telemetry.
- Showing `extracted_titles` in the UI.
- Changing the eval harness or the photo experiment.

## Anti-goals

- Any change to typed-title or pasted-note behavior, results, deadlines, or budgets.
- Image bytes, filenames, or extracted titles appearing in telemetry, logs, or error responses.
- Calling a live LLM from automated tests.

## Owner decisions

1. **Picker:** use the platform picker through `expo-image-picker`, with no custom UI. Single selection. The app ships as a web build (`app.json` `web.output: single`). On the web, the picker is the browser's file input, which mobile browsers already present as camera, photo library, or files.
2. **Chip:** shows "Attached image" with an image icon and no preview. Only one chip at a time.
   - A new attachment replaces the current chip and clears the composer's text.
   - The user removes the chip from inside the composer with Backspace/Delete (see [Composer behavior](#composer-behavior)).
   - Text can be typed while a chip is present. If a search is submitted with both, the photo wins.
   - With the chip removed, a submission is a plain typed (or note) search.
3. **Endpoint:** `POST /api/v1/movies/search` with `Content-Type: multipart/form-data`. The existing `GET` is unchanged.
4. **Photo agent:** a second Pydantic AI agent next to the text agent.
   - Its model comes from `LUMIERE_AI_LLM_PHOTO_MODEL`, which is required and has no default. Startup fails without it.
   - The instructions are fixed, verbatim:

     ```
     Extract only movie titles visible in the supplied photo. Remove commentary and use conventional title spelling. Return one title per movie, in first-occurrence reading order (left to right, top to bottom). Do not guess titles from unreadable fragments. Do not use catalog lookups or external tools.
     ```

     These match `BASELINE_INSTRUCTIONS` in `backend/evals/experiments/movie_title_photo_extraction.py`. Add a keep-in-step comment, as the text agent has.
   - Every other agent and model setting matches the text agent: the same gateway base URL and key, `openai-chat:` prefix validation, `PromptedOutput(list[str])`, the explicit profile that disables JSON modes, `retries=0`, and SDK `max_retries=0`.
   - The one exception is the request timeout: the photo agent uses `request_timeout=30`, because photo extraction takes longer than text extraction. The text agent keeps 20 s.
5. **After extraction:** identical to the note flow, including title cleaning, the 20-title list, the TMDB validation of seven titles within 10 s, `assemble_note_movies`, the `MoviesWriter` offer, and response mapping.
6. **Size limit:** 15 MB (15 × 1024 × 1024 bytes), enforced silently on both frontend and backend. No resizing.
7. **Telemetry:** backend only. It records image size and upload time, plus format (design call), as allowlisted span attributes.
8. **Deadlines:** the upload has its own 60 s limit. A 45 s search deadline starts once the request body has been fully received. That is the note search's 35 s plus the extra 10 s of model time. Pasted-note searches keep 35 s.
9. **Approach A** (below).
10. **Where "Attach image" appears:** only where the example searches appear, as in the wireframes. Once results or a blank result show, the user removes the chip with an empty composer to get back to the starting screen and attach another photo. The owner accepted this two-step re-attach for now.

Platform scope (design call, settled from the project): F008 targets the web build only, which covers desktop and mobile browsers. The app has no native iOS or Android configuration, and the end-to-end tests are browser-only. A native picker path is out of scope.

## Approaches

- **A. Extend the note search to accept a photo. Selected by the owner.**
  - The note use case, renamed `SearchMovieExtract`, takes either note text or a photo and sends it to the matching agent.
  - Admission, the TMDB title phase, assembly, persistence, and the result type are shared.
  - This is the least new code, and the two flows cannot drift apart.
- **B. A separate `SearchMoviePhoto` use case.** It would share an extracted title-validation helper with the note search. Rejected: it adds a second use case that mostly repeats the first, and future changes would need to be made in both places.

Rejected before this choice: shrinking images on the device before upload (owner deferred it).

## Backend design

### Route

`POST /api/v1/movies/search`, `operation_id="searchMoviesByPhoto"` (design call), in `routers/v1/movies.py`.

- **Order of checks.** Run `check_origin` like the other POST routes, then resolve the guest the same way the `GET` route does, then validate the image.
- **Form field.** One file part named `image` (design call). Ignore any other form fields. The frontend sends only the image.
- **Size.** Reject an empty file. Reject a body over the limit before reading it all (see [Upload limit and deadlines](#upload-limit-and-deadlines)).
- **Format detection (design call).** Detect the format from the file's leading bytes, not from the client's `Content-Type` or filename. Accept:

  | Format | Detected by | Media type sent to the model |
  | --- | --- | --- |
  | JPEG | `FF D8 FF` | `image/jpeg` |
  | PNG | `89 50 4E 47 0D 0A 1A 0A` | `image/png` |
  | WebP | `RIFF....WEBP` | `image/webp` |
  | HEIC/HEIF | ISO-BMFF `ftyp` brand `heic`, `heix`, `mif1`, `msf1`, `heim`, `heis` | `image/heic` |

  Anything else is `SearchFailed("invalid_query")`, handled like any invalid query. HEIC passes through without conversion. If the gateway or model rejects it, that is a provider failure, matching the eval's policy. In practice, iOS browsers usually convert HEIC to JPEG when picking from the library.
- **Use case.** Call the generalized use case with the photo input (original bytes plus media type).
- **Response.** Map the result with `note_response`. The response always carries `movies` and `extracted_titles`.
- **Errors and caching.**
  - Every photo response is sent with `Cache-Control: no-store` (design call). Photo results are never browser-cached, and a POST would not be anyway.
  - Errors keep the existing contract: an empty `500` with `no-store` for every search failure, and an empty `413` for an oversized body (design call). The UI treats every non-OK response as blank.

### Response schema

`SearchMoviesResponse.query` becomes optional (design call):

- Present on typed and note responses, as today.
- Absent on photo responses, through `response_model_exclude_unset`.

`SearchMovieNoteResult`, renamed `SearchMovieExtractResult`, gets `query: str | None` to match. Regenerate the OpenAPI contract and TypeScript/Zod definitions. The frontend mapper accepts a missing `query`. The domain `MovieSearchResult.query` becomes optional.

### Use case and ports

- **Use case.** `SearchMovieNote` is renamed `SearchMovieExtract` (owner decision). Rename its module (`search_movie_extract.py`), its result type (`SearchMovieExtractResult`), and the `HttpServices` field (`search_movie_extract`) to match. `SearchMovieExtract.execute` accepts either note text, which is normalized as today, or a photo input (`bytes` plus a media type).
  - Both paths charge `llm_provider` once before extraction and turn any non-cancellation extraction failure into `SearchFailed("provider")`.
  - Everything after extraction is shared code.
  - Span names stay as they are (`movies.search_note`, plus the new `movies.search_photo`), so the existing note telemetry keeps its name. Renaming the shared helpers in `domain/movie_note.py` is optional and left to the builder.
- **Extraction port.** It gains a photo method, or there is a second port. The builder chooses the shape.
- **Adapter.** The adapter in `adapters/outbound/clients/llm_titles/` builds two agents at startup from one `AsyncOpenAI` client: the text agent (`LUMIERE_AI_LLM_MODEL`) and the photo agent (`LUMIERE_AI_LLM_PHOTO_MODEL`, with the photo instructions above).
  - The photo agent receives the image as native multimodal content: Pydantic AI `BinaryContent(data, media_type)`, with no text prompt beyond the instructions (design call).
  - `aclose` closes the shared client once.
- **Configuration.**
  - Add `ai_llm_photo_model: str` to `config.py`, required, with the same `openai-chat:<model-id>` validator.
  - `compose.yaml` requires it with `:?`, like `LUMIERE_AI_LLM_MODEL`.
  - `compose.test.yaml` sets a fixture model, for example `openai-chat:fixture-photo-model`.
  - Update any env templates and docs that list `LUMIERE_AI_LLM_MODEL`.
- **Budgets.** Unchanged and shared with note search: 1 `llm_provider` unit, up to 7 `people_provider` units, and up to 8 units of the guest's per-minute request limit.
- **Dependency.** Add `python-multipart`, which FastAPI needs for form and file parsing.

### Upload limit and deadlines

`FailureBoundary` (`adapters/inbound/http/errors.py`) gains a third case for `POST` to the movie search path. It wraps `receive` to watch the request body:

- **Upload phase:** from when the request reaches the app until the final body chunk (`more_body` false). The limit is 60 s. If the upload exceeds it, the response is the same empty `500` as any other deadline.
- **Search phase:** a 45 s photo search deadline starts when the final chunk arrives. That covers the 30 s photo model timeout, the 10 s TMDB title phase, and the same 5 s margin the note deadline has for guest and admission work.
- **Size cap.**
  - A `Content-Length` larger than the cap gets an immediate empty `413` (`no-store`), without reading the body.
  - The body bytes received are also counted, which covers chunked or lying requests. Crossing the cap ends the request with an empty `413`.
  - The cap allows the 15 MB file plus a small multipart overhead (for example 64 KiB). The route also checks the file part itself against 15 MB exactly.
- **Upload time.** The wrapper records the upload duration in milliseconds and hands it to the route, for example through `scope["state"]`. The builder chooses the mechanism.
- **Other routes.** `GET` deadlines and every other route are unchanged.

Caddy streams request bodies to the backend by default, so the time the backend sees closely tracks the real upload. As a defense in depth (design call), add `request_body { max_size 16MB }` to the `/api/*` handler in both Caddyfiles. No uvicorn flag changes are needed: `--h11-max-incomplete-event-size` limits request heads, not bodies.

### Telemetry

Add a `movies.search_photo` span next to `movies.search_note` in `observability.py`, with the same counts and failure categories. Add these attributes to `_ALLOWED`:

| Attribute | Value |
| --- | --- |
| `image_bytes` | Size of the image file part, in bytes |
| `upload_ms` | Upload duration measured by `FailureBoundary` |
| `image_format` | One of `jpeg`, `png`, `webp`, `heic`, or `unsupported` |

Rejected uploads still record what is known:

- An unsupported format records `image_bytes` and `image_format="unsupported"`.
- An oversized body (`413`) emits no span (design call). The request never reaches the route.

Pydantic AI's native agent instrumentation must not record binary content. The F007 setup already excludes binary content, prompts, and outputs. Verify that this holds for the photo agent, and add a test that exported spans contain no image bytes.

## Frontend design

### Composer behavior

`SearchMoviesScreen` and `useSearchMovies` gain an optional attachment in the Movies pane state.

- **Picking.**
  - **Attach image** opens `ImagePicker.launchImageLibraryAsync({ mediaTypes: ['images'], allowsMultipleSelection: false })`. On the web, this is a native file input that accepts images.
  - Cancelling the picker changes nothing.
  - A successful pick sets the attachment and clears the draft text. It does not submit (design call, consistent with F007's "no paste-triggered submission"). The user submits with Enter/Return or the search icon.
- **When the control shows.** **Attach image** appears in the same phases as the example searches (`initial` and `loading`), and not with results or a blank result.
  - A chip that has been attached but not yet submitted leaves the pane in `initial`, so the control stays visible, and a new pick replaces the chip.
  - Attaching during `loading` does not cancel the running search, just as typing during a text search does not (owner decision).
    - The new chip replaces the old one, and the running search's results still appear when it finishes.
    - Submitting the new chip then starts a new search, which discards the older one through the existing generation rule.
- **Size check (design call: silent).** The frontend reads the picked file's size from the picker's `File` (`asset.file.size`). A file over 15 MB is not attached, and the composer stays as it was.
- **Chip.** "Attached image" and an image icon, drawn with Views like the existing search icon. It sits at the start of the composer row, before the text input, as in the output wireframe.
  - Accessibility label: "Attached image". Not focusable on its own.
  - No preview, and no close button.
- **Removing the chip.**
  - Backspace removes the chip when the caret is at position 0 with no selection, including when the text is empty.
  - Forward Delete removes the chip only when the text is empty.
  - Focus stays in the composer.
  - If text remains after the chip is removed, the text and any results are kept.
  - If the composer is empty after the chip is removed, the pane resets to `initial`, exactly as clearing the text does today. Any in-flight search is cancelled, results are cleared, and the example searches and **Attach image** return. This is how the user gets back to attach another photo.
- **Draft and attachment state.**
  - The pane resets only when both the text and the chip are gone.
  - Clearing the text while a chip is present must not reset the pane. Today `setDraft('')` resets everything, so it needs to check the attachment first.
- **Submitting.**
  - With a chip, submit runs the photo search and ignores the text. The text stays in the composer.
  - Without a chip, submit runs the existing text path unchanged.
- **Duplicate guard and stale responses.**
  - Each attachment has a local identity (a counter). While a photo search for the current attachment is loading, the search button is disabled and shows the spinner, as for a duplicate typed query.
  - Re-submitting the same chip while its results are shown sends a new request.
  - `resultSetKey` uses the attachment identity for photo results.
  - Generations discard late responses, as today.
- **Tab retention.** Leaving and returning to the tab keeps the chip, the text, and the results, as typed drafts are kept today.

### Initial-state layout

Per the input wireframe:

- **Attach image** with its icon sits right-aligned on the "Example searches:" row below the composer.
- The examples list becomes:
  - "Type a movie title"
  - "Paste your movie list note"
  - "Attach a photo or screenshot of your movie collection"

### Request path

`SearchMoviesScreen` → `useSearchMovies` → a photo search use case (or a second method on `SearchMovies`) → `HttpMovieSearchRepository.searchPhoto(image, signal)`.

- **Request.** `POST /api/v1/movies/search` with a `FormData` body containing `image`. The browser sets the multipart boundary. On the web, use the picker's `File`.
- **Deadline.** 110 s, covering the 60 s upload limit plus the 45 s search deadline plus margin. It includes guest-session bootstrap, as today.
- **Failure handling.** Same as text search: any failure maps to `SearchFailed`, the session is invalidated on non-abort failures, and the UI goes blank.

Add `expo-image-picker` at the version that matches Expo SDK 58 (`npx expo install`).

## Testing

No test calls a live LLM or TMDB.

- **Backend unit tests.**
  - Configuration requires and validates `LUMIERE_AI_LLM_PHOTO_MODEL`.
  - The photo agent is built with the photo model and instructions and the shared settings.
  - The image reaches a mocked transport as original bytes with the right media type.
  - The use case runs a photo input through the shared title phase.
  - The route covers the origin check, a missing or empty `image` part, each accepted format, an unsupported format, the 15 MB boundary, `no-store`, and an absent `query`.
  - `FailureBoundary` covers the upload deadline, the 45 s clock starting after the body, the `Content-Length` and streamed-byte 413s, and `upload_ms`.
  - Telemetry attributes are allowlisted, and spans contain no image bytes.
- **Contract.** Run `make generate`, and update the mapper tests for the optional `query`.
- **Frontend tests.**
  - Picker cancel and success.
  - **Attach image** shows only in `initial` and `loading`.
  - Attaching during `loading` replaces the chip without cancelling the running search, and its results still appear.
  - Removing the chip with an empty composer resets to `initial`.
  - Removing the chip with text present keeps the results.
  - Oversized picks are ignored.
  - Picking replaces the chip and clears the text.
  - Backspace and Delete removal rules.
  - Photo wins over text.
  - Plain search after the chip is removed.
  - Clearing the text keeps the chip.
  - Duplicate guard and generations.
  - Tab retention.
  - The repository sends multipart with the 110 s deadline.
- **E2E (`search-movie-photo.spec.ts`).**
  - Upload a small fixture image through the file input.
  - The fixture server's `POST /v1/chat/completions` accepts image content and replies with scripted titles, and `/__counts` reports that an image part was received, without its bytes.
  - Assert the validated rows and the request counts.
  - Re-run the note, typed, tab, and cache regressions.
- **Verification commands.** As in the architecture doc: `make test`, `make lint`, `make generate`, `npm --prefix frontend run export:web`, `npm --prefix e2e run typecheck`, `make test-integration`.

## Documentation

Update `docs/architecture/search-movies.md` with a "Photos" section covering:

- the route
- formats and limits
- deadlines
- telemetry
- configuration

Also add the deadline row, the Caddy body limit, and the new module rows.

## Left to the builder

- **Naming:** the generalized use case, port shape, input types, and the helper that detects formats.
- **Plumbing:** how `upload_ms` gets from `FailureBoundary` to the route's span.
- **Parsing:** how the multipart body is parsed and read into memory. Starlette's spooling is acceptable.
- **Visuals:** exact chip styling and the icon drawing, within the existing theme.
- **Test detail:** test structure and fixture images.

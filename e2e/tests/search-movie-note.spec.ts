import { readFile } from 'node:fs/promises';
import { test, expect, type APIRequestContext, type Page } from '@playwright/test';
import { controlMovies, openMovies, searchInput, searchRow, watchlistResponse } from '../support/movies.ts';
import { fixtureUrl } from '../support/timeline.ts';

interface Counts { movieTotal: number; llmTotal: number; llmLastUserContent: string | null; moviesByQuery: Record<string, number> }
async function counts(request: APIRequestContext): Promise<Counts> { return (await request.get(fixtureUrl + '/__counts')).json(); }
// The single-line composer flattens pasted line breaks; the model receives the note on one line.
const note = (await readFile(new URL('../../docs/samples/input/search-note-1.md', import.meta.url), 'utf8')).replace(/\s*\n\s*/g, ' ').trim();
// The fixture LLM gateway's default output for the sample note.
const noteTitles = JSON.parse(await readFile(new URL('../../backend/evals/datasets/movie-title-text-extraction/search-note-1-output.json', import.meta.url), 'utf8')) as string[];
const movieFixture = JSON.parse(await readFile(new URL('../../docs/samples/api/tmdb/v3/search/movie.json', import.meta.url), 'utf8')) as { results: Record<string, unknown>[] };
const catalogMovie = (id: number, title: string, releaseDate: string) => ({ ...movieFixture.results[0], id, title, original_title: title, release_date: releaseDate });
const truman = catalogMovie(37165, 'The Truman Show', '1998-06-04');
const whiplash = catalogMovie(244786, 'Whiplash', '2014-10-10');
const parasite = catalogMovie(496243, 'Parasite', '2019-05-30');
const blackSwan = catalogMovie(44214, 'Black Swan', '2010-12-03');

async function submit(page: Page, query: string) {
  await searchInput(page).fill(query);
  const finished = page.waitForResponse(r => r.url().includes('/api/v1/movies/search?'), { timeout: 45_000 });
  await searchInput(page).press('Enter');
  return finished;
}

test.beforeEach(async ({ request }) => { await controlMovies(request); });

test('pasted note shows validated rows with actions', async ({ page, request }) => {
  await controlMovies(request, {
    'The Truman Show': { results: [truman] },
    Whiplash: { results: [whiplash] },
    Parasite: { results: [parasite] },
    'Knives Out': { empty: true },
    'Get Out': { status: 500 },
    Interstellar: { results: [whiplash] },
    'Black Swan': { results: [blackSwan] },
  });
  await openMovies(page);
  const response = await submit(page, note);
  expect(response.status()).toBe(200);
  // Get Out's provider failure is transient, so this partial result is not cached.
  expect(response.headers()['cache-control']).toBe('no-store');
  const body = await response.json() as { query: string; movies: { provider: string; provider_id: number; title: string }[]; extracted_titles: string[] };
  expect(body.query).toBe(note);
  expect(body.movies.map(movie => movie.title)).toEqual(['The Truman Show', 'Whiplash', 'Parasite', 'Black Swan']);
  expect(body.movies.every(movie => movie.provider === 'tmdb' && movie.provider_id > 0)).toBe(true);
  expect(body.extracted_titles).toEqual(noteTitles.slice(0, 20));
  for (const [index, title] of ['The Truman Show', 'Whiplash', 'Parasite', 'Black Swan'].entries()) {
    await expect(searchRow(page, index)).toContainText(title);
  }
  await expect(searchRow(page, 4)).toHaveCount(0);
  await searchRow(page, 0).hover();
  await expect(searchRow(page, 0).getByRole('button')).toHaveText(['Add +', 'Seen?']);
  // Wait for the background write of the displayed rows by saving the last one directly.
  await expect.poll(async () => (await page.request.post('/api/v1/watchlist', { data: { provider: 'tmdb', provider_id: blackSwan.id, seen: false } })).status(),
    { timeout: 10000 }).toBe(200);
  await searchRow(page, 0).hover();
  const saved = watchlistResponse(page, 'POST');
  await searchRow(page, 0).getByRole('button', { name: 'Add +' }).click();
  expect((await saved).status()).toBe(200);
  await expect(searchRow(page, 0).getByRole('status').first()).toHaveText('Added ✓');
  const seen = await counts(request);
  expect(seen).toMatchObject({ llmTotal: 1, movieTotal: 7, llmLastUserContent: note });
  expect(seen.moviesByQuery['Prisoners']).toBeUndefined();
});

test('typed title still searches the catalog', async ({ page, request }) => {
  await openMovies(page);
  const response = await submit(page, 'About Time');
  expect(response.status()).toBe(200);
  expect((await response.json()).movies).toHaveLength(7);
  await expect(searchRow(page, 6)).toBeVisible();
  await expect(searchRow(page, 0).getByRole('button')).toHaveText(['Add +', 'Seen?']);
  expect(await counts(request)).toMatchObject({ movieTotal: 1, llmTotal: 0 });
});

// An em dash percent-encodes to 9 bytes and an emoji to 12 (~24 KB of URL), past uvicorn's and Caddy's defaults.
for (const character of ['—', '😀']) test(`2000-code-point note of ${character} is accepted end to end`, async ({ page, request }) => {
  await controlMovies(request, { Whiplash: { results: [whiplash] } }, { titles: ['Whiplash'] });
  await openMovies(page);
  const response = await submit(page, character.repeat(2000));
  expect(response.status()).toBe(200);
  await expect(searchRow(page, 0)).toContainText('Whiplash');
  expect((await counts(request)).llmLastUserContent).toBe(character.repeat(2000));
});

test('slow extraction outlasts the typed-search deadline', async ({ page, request }) => {
  test.setTimeout(60_000);
  await controlMovies(request, { Parasite: { results: [parasite] } }, { delayMs: 9000, titles: ['Parasite'] });
  await openMovies(page);
  const response = await submit(page, note);
  expect(response.status()).toBe(200);
  await expect(searchRow(page, 0)).toContainText('Parasite');
});

test('gateway failure is silent', async ({ page, request }) => {
  await controlMovies(request, {}, { status: 500 });
  await openMovies(page);
  const response = await submit(page, note);
  expect(response.status()).toBe(500);
  expect(response.headers()['cache-control']).toBe('no-store');
  await expect(page.getByRole('button', { name: 'Search', exact: true })).toHaveAttribute('aria-busy', 'false');
  await expect(searchRow(page)).toHaveCount(0);
  await expect(page.getByText(/no results|try again|error|unavailable/i)).toHaveCount(0);
  expect((await counts(request)).llmTotal).toBe(1);
});

// The sample note as written, line breaks and all, as a clipboard would carry it.
const writtenNote = (await readFile(new URL('../../docs/samples/input/search-note-1.md', import.meta.url), 'utf8')).trim();
/** Dispatches a real paste event carrying `text` on the composer. */
async function paste(page: Page, text: string) {
  await searchInput(page).evaluate((node, value) => {
    const data = new DataTransfer();
    data.setData('text/plain', value);
    node.dispatchEvent(new ClipboardEvent('paste', { bubbles: true, cancelable: true, clipboardData: data }));
  }, text);
}
const noteChip = (page: Page) => page.getByLabel('Pasted note', { exact: true });

test('a long paste becomes a Pasted note chip and searches the note with its line breaks', async ({ page }) => {
  expect(writtenNote).toContain('\n');
  await openMovies(page);
  await paste(page, '\n' + writtenNote + '\n\n');
  await expect(noteChip(page)).toBeVisible();
  await expect(searchInput(page)).toHaveValue('');
  const finished = page.waitForResponse(r => r.url().includes('/api/v1/movies/search?'), { timeout: 45_000 });
  await searchInput(page).press('Enter');
  const response = await finished;
  expect(new URL(response.url()).searchParams.get('query')).toBe(writtenNote);
  expect(response.status()).toBe(200);
});

test('a short paste is text, and a long typed query searches as a note without a chip', async ({ page }) => {
  await openMovies(page);
  await paste(page, 'Twenty characters ok');
  await expect(noteChip(page)).toHaveCount(0);
  await searchInput(page).fill(note);
  await expect(noteChip(page)).toHaveCount(0);
  const response = await submit(page, note);
  expect(response.status()).toBe(200);
  // Only a note search reports the titles it extracted.
  expect(await response.json()).toHaveProperty('extracted_titles');
});

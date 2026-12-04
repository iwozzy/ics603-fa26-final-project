import { readFile } from 'node:fs/promises';
import { test, expect, type APIRequestContext, type Page } from '@playwright/test';
import { controlMovies, openMovies, searchInput, searchRow } from '../support/movies.ts';
import { fixtureUrl } from '../support/timeline.ts';

interface Counts { movieTotal: number; llmTotal: number; llmLastUserContent: string | null }
async function counts(request: APIRequestContext): Promise<Counts> { return (await request.get(fixtureUrl + '/__counts')).json(); }
// The single-line composer flattens pasted line breaks; the model receives the note on one line.
const note = (await readFile(new URL('../../docs/samples/input/search-note-1.md', import.meta.url), 'utf8')).replace(/\s*\n\s*/g, ' ').trim();

async function submit(page: Page, query: string) {
  await searchInput(page).fill(query);
  const finished = page.waitForResponse(r => r.url().includes('/api/v1/movies/search?'), { timeout: 45_000 });
  await searchInput(page).press('Enter');
  return finished;
}

test.beforeEach(async ({ request }) => { await controlMovies(request); });

test('pasted note shows twenty extracted titles without actions', async ({ page, request }) => {
  await openMovies(page);
  const response = await submit(page, note);
  expect(response.status()).toBe(200);
  expect(response.headers()['cache-control']).toBe('private, max-age=300');
  const body = await response.json() as { query: string; movies: { provider: string | null; provider_id: number | null; title: string }[] };
  expect(body.query).toBe(note);
  expect(body.movies).toHaveLength(20);
  expect(body.movies.every(movie => movie.provider === null && movie.provider_id === null)).toBe(true);
  for (const [index, title] of ['The Truman Show', 'Whiplash', 'Parasite'].entries()) {
    await expect(searchRow(page, index)).toHaveText(title);
    await expect(searchRow(page, index).getByTestId('movie-search-poster-placeholder')).toBeVisible();
  }
  await expect(searchRow(page, 19)).toBeVisible();
  await expect(searchRow(page, 20)).toHaveCount(0);
  await expect(page.getByTestId('movie-search-poster-placeholder')).toHaveCount(20);
  await searchRow(page, 0).hover();
  await expect(page.getByRole('button', { name: /Add \+|Seen\?/ })).toHaveCount(0);
  const seen = await counts(request);
  expect(seen).toMatchObject({ llmTotal: 1, movieTotal: 0, llmLastUserContent: note });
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
  await controlMovies(request, {}, { titles: ['Whiplash'] });
  await openMovies(page);
  const response = await submit(page, character.repeat(2000));
  expect(response.status()).toBe(200);
  await expect(searchRow(page, 0)).toHaveText('Whiplash');
  expect((await counts(request)).llmLastUserContent).toBe(character.repeat(2000));
});

test('slow extraction outlasts the typed-search deadline', async ({ page, request }) => {
  test.setTimeout(60_000);
  await controlMovies(request, {}, { delayMs: 9000, titles: ['Parasite'] });
  await openMovies(page);
  const response = await submit(page, note);
  expect(response.status()).toBe(200);
  await expect(searchRow(page, 0)).toHaveText('Parasite');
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

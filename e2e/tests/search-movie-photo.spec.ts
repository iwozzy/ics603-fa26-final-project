import { readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { test, expect, type APIRequestContext, type Page } from '@playwright/test';
import { attachPhoto, controlMovies, openMovies, searchInput, searchRow } from '../support/movies.ts';
import { fixtureUrl } from '../support/timeline.ts';

interface Counts { llmTotal: number; llmLastModel: string | null; llmLastImageMediaTypes: string[]; movieTotal: number; moviesByQuery: Record<string, number> }
async function counts(request: APIRequestContext): Promise<Counts> { return (await request.get(fixtureUrl + '/__counts')).json(); }

const photo = fileURLToPath(new URL('../../docs/samples/input/search-photo-6-dvd-public.jpg', import.meta.url));
const movieFixture = JSON.parse(await readFile(new URL('../../docs/samples/api/tmdb/v3/search/movie.json', import.meta.url), 'utf8')) as { results: Record<string, unknown>[] };
const catalogMovie = (id: number, title: string, releaseDate: string) => ({ ...movieFixture.results[0], id, title, original_title: title, release_date: releaseDate });
const titles = ['The Little Mermaid', 'The Incredibles', 'The Jungle Book'];
const scenarios = {
  'The Little Mermaid': { results: [catalogMovie(10144, 'The Little Mermaid', '1989-11-17')] },
  'The Incredibles': { results: [catalogMovie(9806, 'The Incredibles', '2004-10-27')] },
  'The Jungle Book': { results: [catalogMovie(278927, 'The Jungle Book', '2016-04-07')] },
};
const chip = (page: Page) => page.getByLabel('Attached image');
const photoResponse = (page: Page) => page.waitForResponse(r => r.url().endsWith('/api/v1/movies/search') && r.request().method() === 'POST');

test.beforeEach(async ({ request }) => { await controlMovies(request, scenarios, { titles }); });

test('photo shows validated rows with actions', async ({ page, request }) => {
  await openMovies(page);
  await attachPhoto(page, photo);
  await expect(chip(page)).toBeVisible();
  const finished = photoResponse(page);
  await searchInput(page).press('Enter');
  const response = await finished;
  expect(response.status()).toBe(200);
  expect(response.headers()['cache-control']).toBe('no-store');
  const body = await response.json() as { query?: string; movies: { title: string }[]; extracted_titles: string[] };
  expect(body.query).toBeUndefined();
  expect(body.extracted_titles).toEqual(titles);
  for (const [index, title] of titles.entries()) await expect(searchRow(page, index)).toContainText(title);
  await expect(searchRow(page, 3)).toHaveCount(0);
  await searchRow(page, 0).hover();
  await expect(searchRow(page, 0).getByRole('button')).toHaveText(['Add +', 'Seen?']);
  expect(await counts(request)).toMatchObject({ llmTotal: 1, llmLastModel: 'fixture-photo-model', llmLastImageMediaTypes: ['image/jpeg'], movieTotal: 3 });
});

test('photo wins over typed text', async ({ page, request }) => {
  const gets: string[] = [];
  page.on('request', r => { if (r.url().includes('/api/v1/movies/search?')) gets.push(r.url()); });
  await openMovies(page);
  await attachPhoto(page, photo);
  await expect(chip(page)).toBeVisible();
  await searchInput(page).fill('Whiplash');
  const finished = photoResponse(page);
  await searchInput(page).press('Enter');
  expect((await finished).status()).toBe(200);
  await expect(searchRow(page, 0)).toContainText('The Little Mermaid');
  await expect(searchInput(page)).toHaveValue('Whiplash');
  expect(gets).toEqual([]);
  expect(await counts(request)).toMatchObject({ llmTotal: 1, llmLastModel: 'fixture-photo-model' });
});

test('oversized photo is not attached', async ({ page, request }) => {
  await openMovies(page);
  await searchInput(page).fill('kept');
  await attachPhoto(page, { name: 'big.jpg', mimeType: 'image/jpeg', buffer: Buffer.alloc(15 * 1024 * 1024 + 1, 0xff) });
  await expect(page.getByRole('button', { name: 'Attach image' })).toBeVisible();
  await expect(chip(page)).toHaveCount(0);
  await expect(searchInput(page)).toHaveValue('kept');
  expect((await counts(request)).llmTotal).toBe(0);
});

test('removing the chip returns to plain search', async ({ page, request }) => {
  await openMovies(page);
  await attachPhoto(page, photo);
  await expect(chip(page)).toBeVisible();
  await searchInput(page).focus();
  await searchInput(page).press('Backspace');
  await expect(chip(page)).toHaveCount(0);
  await expect(searchInput(page)).toBeFocused();
  await searchInput(page).fill('The Jungle Book');
  const finished = page.waitForResponse(r => r.url().includes('/api/v1/movies/search?') && r.request().method() === 'GET');
  await searchInput(page).press('Enter');
  expect((await finished).status()).toBe(200);
  await expect(searchRow(page, 0)).toContainText('The Jungle Book');
  expect((await counts(request)).llmTotal).toBe(0);
});

test('photo results survive tab switch', async ({ page }) => {
  await openMovies(page);
  await attachPhoto(page, photo);
  await expect(chip(page)).toBeVisible();
  const finished = photoResponse(page);
  await searchInput(page).press('Enter');
  expect((await finished).status()).toBe(200);
  await expect(searchRow(page, 2)).toContainText('The Jungle Book');
  await page.getByRole('tab', { name: 'Cast & Crew' }).click();
  await page.getByRole('tab', { name: 'Movies' }).click();
  await expect(chip(page)).toBeVisible();
  await expect(searchRow(page, 0)).toContainText('The Little Mermaid');
  await expect(searchRow(page, 2)).toContainText('The Jungle Book');
});

test('backspace while editing text keeps the chip', async ({ page }) => {
  await openMovies(page);
  await attachPhoto(page, photo);
  await expect(chip(page)).toBeVisible();
  await searchInput(page).pressSequentially('abc');
  await searchInput(page).press('Backspace');
  await expect(searchInput(page)).toHaveValue('ab');
  await expect(chip(page)).toBeVisible();
  await searchInput(page).press('Home');
  await searchInput(page).press('Backspace');
  await expect(chip(page)).toHaveCount(0);
  await expect(searchInput(page)).toHaveValue('ab');
});

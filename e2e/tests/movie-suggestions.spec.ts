import { readFile } from 'node:fs/promises';
import { test, expect, type APIRequestContext, type Page } from '@playwright/test';
import { controlMovies, openMovies, saveFromSearch, saveFromSuggestion, searchInput, searchRow, suggestionRow } from '../support/movies.ts';
import { fixtureUrl, nav } from '../support/timeline.ts';

interface Counts { llmTotal: number; llmLastModel: string | null; llmLastUserContent: string | null; moviesByQuery: Record<string, number> }
async function counts(request: APIRequestContext): Promise<Counts> { return (await request.get(fixtureUrl + '/__counts')).json(); }
const movieFixture = JSON.parse(await readFile(new URL('../../docs/samples/api/tmdb/v3/search/movie.json', import.meta.url), 'utf8')) as { results: Record<string, unknown>[] };
const catalogMovie = (id: number, title: string, releaseDate: string) => ({ ...movieFixture.results[0], id, title, original_title: title, release_date: releaseDate });
const arrival = catalogMovie(329865, 'Arrival', '2016-11-10');
const her = catalogMovie(152601, 'Her', '2013-12-18');
const moon = catalogMovie(17431, 'Moon', '2009-06-12');
const TITLES = ['Arrival', 'Her', 'Moon'];
const scenarios = { Arrival: { results: [arrival] }, Her: { results: [her] }, Moon: { results: [moon] } };

const WAND = 'Ask Lumière for suggestions';
const tab = (page: Page, name: 'Saved' | 'Seen' | 'Suggested') => page.getByRole('tab', { name, exact: true });
const wand = (page: Page) => page.getByRole('button', { name: WAND });
const suggestions = (page: Page) => page.getByTestId(/^movie-suggestion-/).filter({ visible: true });
const watchRows = (page: Page) => page.getByTestId(/^watchlist-movie-/).filter({ visible: true });
const suggestionResponse = (page: Page) => page.waitForResponse(r => r.url().endsWith('/api/v1/movies/suggestions') && r.request().method() === 'POST', { timeout: 45_000 });

async function openSuggested(page: Page) {
  await page.goto('/watchlist');
  await tab(page, 'Suggested').click();
  await expect(wand(page)).toBeVisible();
}
/** Presses the wand and waits for the server's answer. */
async function cast(page: Page) {
  const response = suggestionResponse(page);
  await wand(page).click();
  return response;
}

test.beforeEach(async ({ request }) => { await controlMovies(request, scenarios, { titles: TITLES }); });

test('cast shows three suggestions', async ({ page, request }) => {
  await openSuggested(page);
  const response = await cast(page);
  expect(response.status()).toBe(200);
  expect(response.headers()['cache-control']).toBe('no-store');
  await expect(suggestions(page)).toHaveCount(3);
  for (const [index, title] of TITLES.entries()) await expect(suggestionRow(page, index)).toContainText(title);
  await expect(wand(page)).toHaveCount(0);
  expect(await counts(request)).toMatchObject({ llmTotal: 1, llmLastModel: 'fixture-suggestion-model', llmLastUserContent: '{"following":[],"watchlist":[],"seen":[]}' });
});

test('casting is announced and the wand cannot be pressed twice', async ({ page, request }) => {
  await controlMovies(request, scenarios, { titles: TITLES, delayMs: 2000 });
  await openSuggested(page);
  const response = suggestionResponse(page);
  await wand(page).focus(); await page.keyboard.press('Enter');
  await expect(page.getByText('Lumière is finding suggestions')).toHaveCount(1);
  await expect(page.locator('#watchlist-panel-suggested [aria-busy="true"]')).toHaveCount(1);
  await expect(wand(page)).toHaveAttribute('aria-disabled', 'true');
  await page.keyboard.press('Enter'); await page.keyboard.press(' ');
  await wand(page).click({ force: true });
  await response;
  await expect(suggestions(page)).toHaveCount(3);
  expect((await counts(request)).llmTotal).toBe(1);
});

test('prompt carries saved and seen titles', async ({ page, request }) => {
  await controlMovies(request, scenarios, { titles: TITLES });
  await openMovies(page);
  const searched = page.waitForResponse(r => r.url().includes('/api/v1/movies/search?'));
  await searchInput(page).fill('About Time'); await searchInput(page).press('Enter');
  const { movies } = await (await searched).json() as { movies: { title: string }[] };
  await expect(searchRow(page, 1)).toBeVisible();
  await saveFromSearch(page, 0, 'Add +');
  await saveFromSearch(page, 1, 'Seen?');
  await nav(page, 'Watchlist').click();
  await tab(page, 'Suggested').click();
  expect((await cast(page)).status()).toBe(200);
  const prompt = (await counts(request)).llmLastUserContent!;
  expect(prompt).toBe(JSON.stringify({ following: [], watchlist: [movies[0].title], seen: [movies[1].title] }));
});

test('Add + from Suggested lands on Saved; Seen? lands on Seen', async ({ page }) => {
  await openSuggested(page);
  await cast(page);
  await expect(suggestions(page)).toHaveCount(3);
  await saveFromSuggestion(page, 0, 'Add +');
  await saveFromSuggestion(page, 1, 'Seen?');
  await suggestionRow(page, 0).hover();
  await expect(suggestionRow(page, 0).getByRole('status')).toHaveText('Added ✓');
  await suggestionRow(page, 1).hover();
  await expect(suggestionRow(page, 1).getByRole('status')).toHaveText(['Added ✓', 'Seen ✓']);
  await expect(suggestions(page)).toHaveCount(3);
  await tab(page, 'Saved').click();
  await expect(watchRows(page)).toHaveCount(1); await expect(watchRows(page)).toContainText('Arrival');
  await tab(page, 'Seen').click();
  await expect(watchRows(page)).toHaveCount(1); await expect(watchRows(page)).toContainText('Her');
});

test('suggestions survive a sidebar round trip', async ({ page, request }) => {
  await openSuggested(page);
  await cast(page);
  await expect(suggestions(page)).toHaveCount(3);
  await nav(page, 'Search').click(); await expect(page).toHaveURL(/\/$/);
  await nav(page, 'Watchlist').click();
  await expect(tab(page, 'Suggested')).toHaveAttribute('aria-selected', 'true');
  await expect(suggestions(page)).toHaveCount(3);
  await expect(wand(page)).toHaveCount(0);
  expect((await counts(request)).llmTotal).toBe(1);
});

test('switching tabs mid-cast still lands the suggestions', async ({ page, request }) => {
  await controlMovies(request, scenarios, { titles: TITLES, delayMs: 2000 });
  await openSuggested(page);
  const response = suggestionResponse(page);
  await wand(page).click();
  await tab(page, 'Saved').click();
  await nav(page, 'Search').click();
  await response;
  await nav(page, 'Watchlist').click();
  await expect(tab(page, 'Saved')).toHaveAttribute('aria-selected', 'true');
  await tab(page, 'Suggested').click();
  await expect(suggestions(page)).toHaveCount(3);
  expect((await counts(request)).llmTotal).toBe(1);
});

test('reload brings the wand back and keeps added movies', async ({ page }) => {
  await openSuggested(page);
  await cast(page);
  await expect(suggestions(page)).toHaveCount(3);
  await saveFromSuggestion(page, 2, 'Add +');
  await page.reload();
  await expect(tab(page, 'Saved')).toHaveAttribute('aria-selected', 'true');
  await expect(watchRows(page)).toHaveCount(1); await expect(watchRows(page)).toContainText('Moon');
  await tab(page, 'Suggested').click();
  await expect(wand(page)).toBeVisible();
  await expect(suggestions(page)).toHaveCount(0);
});

test('slow generation outlasts the 8 s client default', async ({ page, request }) => {
  test.setTimeout(60_000);
  await controlMovies(request, scenarios, { titles: TITLES, delayMs: 12_000 });
  await openSuggested(page);
  expect((await cast(page)).status()).toBe(200);
  await expect(suggestions(page)).toHaveCount(3);
});

test('gateway failure is silent', async ({ page, request }) => {
  await controlMovies(request, scenarios, { titles: TITLES, status: 500 });
  await openSuggested(page);
  const response = await cast(page);
  expect(response.status()).toBe(500);
  expect(await response.body()).toHaveLength(0);
  await expect(wand(page)).toHaveCount(0);
  await expect(suggestions(page)).toHaveCount(0);
  await expect(page.locator('#watchlist-panel-suggested').getByText(/./)).toHaveCount(0);
  expect((await counts(request)).llmTotal).toBe(1);
});

/** Keyboard focus is inside the Suggested panel, not dropped to the document body. */
const focusInSuggestedPanel = (page: Page) => page.evaluate(() => {
  const active = document.activeElement;
  return active !== null && active !== document.body && document.getElementById('watchlist-panel-suggested')!.contains(active);
});

for (const outcome of ['results', 'blank'] as const) {
  test(`keyboard focus stays in the panel when the wand fades (${outcome})`, async ({ page, request }) => {
    if (outcome === 'blank') await controlMovies(request, scenarios, { titles: TITLES, status: 500 });
    await openSuggested(page);
    const response = suggestionResponse(page);
    await wand(page).focus(); await page.keyboard.press('Enter');
    await response;
    await expect(wand(page)).toHaveCount(0);
    await expect(suggestions(page)).toHaveCount(outcome === 'results' ? 3 : 0);
    await expect.poll(() => focusInSuggestedPanel(page)).toBe(true);
    if (outcome === 'results') {
      await page.keyboard.press('Tab');
      await expect.poll(() => page.evaluate(() => document.getElementById('watchlist-panel-suggested')!.contains(document.activeElement)
        && document.activeElement?.getAttribute('role') === 'button')).toBe(true);
    }
  });
}

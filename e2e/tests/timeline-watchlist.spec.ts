import { expect, test } from '@playwright/test';
import { openMovies, saveFromSearch, searchInput, searchRow } from '../support/movies.ts';
import { embeddingAxes, enter, fixtureUrl, nav, region, searchable, timelinePath } from '../support/timeline.ts';

const ABOUT_TIME = 122906;
// Earlier specs may already have embedded About Time, and the worker never replaces a vector,
// so match on the fixture's fallback axis (any text without a scripted key) rather than a key.
const MATCHING = "Tim's father reveals a family secret";
const NON_MATCHING = 'a submarine heist under the polar ice';

test('a movie saved from search appears on the Timeline and is found by storyline', async ({ page }) => {
  // /__control replaces the whole scenario, so movie search and embeddings go in one call.
  expect((await page.request.post(fixtureUrl + '/__control', {
    data: { movieScenarios: {}, ...embeddingAxes({ 'submarine heist': 0 }) },
  })).ok()).toBe(true);

  await openMovies(page);
  const response = page.waitForResponse(r => r.url().includes('/api/v1/movies/search'));
  await searchInput(page).fill('About Time'); await searchInput(page).press('Enter');
  const { movies } = await (await response).json() as { movies: { provider_id: number }[] };
  const index = movies.findIndex(movie => movie.provider_id === ABOUT_TIME);
  expect(index).toBeGreaterThanOrEqual(0);
  await expect(searchRow(page, index)).toBeVisible();
  await saveFromSearch(page, index);

  // The guest follows nobody: the saved movie is the whole timeline.
  await enter(page, () => nav(page, 'Timeline').click());
  await expect(region(page).getByRole('heading')).toHaveText(['About Time']);

  await searchable(page, MATCHING, 1);
  const filtered = await page.request.get(timelinePath + '?' + new URLSearchParams({ q: NON_MATCHING }));
  expect(filtered.status()).toBe(200);
  expect((await filtered.json()).items).toEqual([]);
});

import { expect, type APIRequestContext, type Page } from '@playwright/test';
import { fixtureUrl } from './timeline.ts';

export const searchInput = (page: Page) => page.getByRole('textbox', { name: 'Search movies' });
export const searchRow = (page: Page, index = 0) => page.getByTestId('movie-search-result-' + index);

/** Resets the fixture TMDB server, optionally scripting movie search results. */
export async function controlMovies(request: APIRequestContext, movieScenarios = {}) {
  await request.post(fixtureUrl + '/__control', { data: { movieScenarios } });
}

export async function openMovies(page: Page) {
  await page.goto('/'); await page.getByRole('tab', { name: 'Movies' }).click();
}

export const watchlistResponse = (page: Page, method: 'POST' | 'DELETE' | 'PATCH') =>
  page.waitForResponse(r => r.url().endsWith('/api/v1/watchlist') && r.request().method() === method);

/** Presses a search row's action until the save succeeds; a failed save must roll back to the same button. */
export async function saveFromSearch(page: Page, index: number, label: 'Add +' | 'Seen?' = 'Add +') {
  // Explicit, bounded user retries accommodate best-effort catalog persistence.
  for (let attempt = 0; attempt < 5; attempt++) {
    await searchRow(page, index).hover();
    const button = searchRow(page, index).getByRole('button', { name: label });
    await expect(button).toBeVisible();
    const completed = watchlistResponse(page, 'POST');
    await button.click();
    const response = await completed;
    if (response.status() === 200) return;
    expect(response.status()).toBe(500); await expect(button).toBeVisible();
  }
  throw new Error('Movie was not persisted within five explicit user attempts');
}

import { expect, type APIRequestContext, type Locator, type Page } from '@playwright/test';
import { fixtureUrl } from './timeline.ts';

export const searchInput = (page: Page) => page.getByRole('textbox', { name: 'Search movies' });
export const searchRow = (page: Page, index = 0) => page.getByTestId('movie-search-result-' + index);
export const suggestionRow = (page: Page, index = 0) => page.getByTestId('movie-suggestion-' + index);

/** Scripts the fixture gateway's chat completion for pasted-note searches. */
export interface LlmScenario { delayMs?: number; status?: number; titles?: string[] }

/** Resets the fixture TMDB server, optionally scripting movie search results and the LLM gateway. */
export async function controlMovies(request: APIRequestContext, movieScenarios = {}, llm?: LlmScenario) {
  await request.post(fixtureUrl + '/__control', { data: { movieScenarios, llm } });
}

/** Picks a photo through the browser's file chooser behind **Attach image**; the chip appears once the picker has read the file. */
export async function attachPhoto(page: Page, file: string | { name: string; mimeType: string; buffer: Buffer }) {
  const chooser = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: 'Attach image' }).click();
  await (await chooser).setFiles(file);
}

export async function openMovies(page: Page) {
  await page.goto('/'); await page.getByRole('tab', { name: 'Movies' }).click();
}

export const watchlistResponse = (page: Page, method: 'POST' | 'DELETE' | 'PATCH') =>
  page.waitForResponse(r => r.url().endsWith('/api/v1/watchlist') && r.request().method() === method);

/** Presses a search row's action until the save succeeds; a failed save must roll back to the same button. */
export async function saveFromSearch(page: Page, index: number, label: 'Add +' | 'Seen?' = 'Add +') {
  await saveFromRow(page, searchRow(page, index), label);
}

/** Presses a suggestion row's action until the save succeeds, as {@link saveFromSearch} does. */
export async function saveFromSuggestion(page: Page, index: number, label: 'Add +' | 'Seen?' = 'Add +') {
  await saveFromRow(page, suggestionRow(page, index), label);
}

async function saveFromRow(page: Page, row: Locator, label: 'Add +' | 'Seen?') {
  // Explicit, bounded user retries accommodate best-effort catalog persistence.
  for (let attempt = 0; attempt < 5; attempt++) {
    await row.hover();
    const button = row.getByRole('button', { name: label });
    await expect(button).toBeVisible();
    const completed = watchlistResponse(page, 'POST');
    await button.click();
    const response = await completed;
    if (response.status() === 200) return;
    expect(response.status()).toBe(500); await expect(button).toBeVisible();
  }
  throw new Error('Movie was not persisted within five explicit user attempts');
}

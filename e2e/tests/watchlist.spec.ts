import { test, expect, type Page } from '@playwright/test';
import { controlMovies, openMovies, saveFromSearch, searchInput, searchRow, watchlistResponse } from '../support/movies.ts';
import { gate, nav } from '../support/timeline.ts';
import { profileJson } from '../support/profile.ts';

const rows = (page: Page) => page.getByTestId(/^watchlist-movie-/).filter({ visible: true });
const watchRow = (page: Page, id: number) => page.getByTestId('watchlist-movie-tmdb:' + id);
const tab = (page: Page, name: 'Saved' | 'Seen' | 'Suggested') => page.getByRole('tab', { name, exact: true });
interface Candidate { provider_id: number; title: string; release_date: string | null; overview: string | null }

/** Opens Movies search and returns the server's candidates in row order. */
async function searchMovies(page: Page): Promise<Candidate[]> {
  await openMovies(page);
  const response = page.waitForResponse(r => r.url().includes('/api/v1/movies/search'));
  await searchInput(page).fill('About Time'); await searchInput(page).press('Enter');
  const body = await (await response).json() as { movies: Candidate[] };
  await expect(searchRow(page)).toBeVisible();
  return body.movies;
}
/** Returns to Movies search and repeats the query, as a person would after reload. */
async function backToSearch(page: Page) {
  await nav(page, 'Search').click(); await page.getByRole('tab', { name: 'Movies' }).click();
  await searchInput(page).fill('About Time'); await searchInput(page).press('Enter');
  await expect(searchRow(page)).toBeVisible();
}
/** Saves the given search rows and opens the Watchlist through the sidebar. */
async function seed(page: Page, indices: number[]): Promise<Candidate[]> {
  const movies = await searchMovies(page);
  for (const index of indices) await saveFromSearch(page, index);
  await nav(page, 'Watchlist').click(); await expect(rows(page)).toHaveCount(indices.length);
  return indices.map(index => movies[index]);
}
const ids = async (page: Page) => (await rows(page).evaluateAll(nodes => nodes.map(node => node.getAttribute('data-testid'))))
  .map(id => Number(id!.split(':')[1]));
const newestFirst = (movies: Candidate[]) => [...movies].sort((a, b) => (b.release_date ?? '9999').localeCompare(a.release_date ?? '9999')).map(m => m.provider_id);
/** Keyboard focus is on the list itself, not lost to the document body. */
const focusOnListFallback = (page: Page) => page.evaluate(() => {
  const active = document.activeElement;
  return active !== null && active !== document.body && active.getAttribute('tabindex') === '-1';
});
test.beforeEach(async ({ request }) => { await controlMovies(request); });

test('sidebar opens Watchlist and lists saved movies newest release first', async ({ page }) => {
  const saved = await seed(page, [0, 1, 2]);
  expect(new Set(saved.map(m => m.release_date)).size).toBe(3);
  await expect(page).toHaveURL(/\/watchlist$/);
  await expect(nav(page, 'Watchlist')).toHaveAttribute('aria-current', 'page');
  expect(await ids(page)).toEqual(newestFirst(saved));
  for (const movie of saved) {
    const metadata = watchRow(page, movie.provider_id).getByTestId('movie-search-metadata');
    await expect(metadata).toContainText(movie.release_date!.slice(0, 4));
    await expect(watchRow(page, movie.provider_id).getByText(movie.title, { exact: true })).toBeVisible();
  }
});

test('routed profile: undated movies appear first and same-date movies by title', async ({ page }) => {
  const movie = (provider_id: number, title: string, release_date: string | null) =>
    ({ id: provider_id, provider: 'tmdb', provider_id, title, release_date, poster_image_url: null, overview: 'Overview ' + provider_id, seen: false });
  // Deliberately out of order: the client sorts its projection.
  const movies = [movie(1, 'Old', '2013-01-01'), movie(2, 'Zed', '2020-05-01'), movie(3, 'B', null),
    movie(4, 'Alpha', '2020-05-01'), movie(5, 'A', null)];
  await page.route('**/api/v1/profile', route => route.fulfill({ json: profileJson([], movies) }));
  await page.goto('/watchlist');
  await expect(rows(page)).toHaveCount(5);
  expect(await ids(page)).toEqual([5, 3, 4, 2, 1]);
  await expect(watchRow(page, 5).getByTestId('movie-search-metadata')).toHaveText('Overview 5');
  await expect(watchRow(page, 4).getByTestId('movie-search-metadata')).toHaveText('2020 · Overview 4');
});

for (const [width, fontSize] of [[320, '27px'], [360, '27px'], [375, '27px']] as const) {
  test(`at ${width}px the Watchlist tabs use Search's large style and fit`, async ({ page }) => {
    await page.setViewportSize({ width, height: 700 });
    await page.route('**/api/v1/profile', route => route.fulfill({ json: profileJson() }));
    const style = (name: string) => page.getByRole('tab', { name, exact: true }).locator('div[dir]').first()
      .evaluate(node => { const css = getComputedStyle(node); return { fontSize: css.fontSize, textTransform: css.textTransform, letterSpacing: css.letterSpacing }; });
    await page.goto('/');
    const search = await style('Movies');
    await page.goto('/watchlist');
    for (const name of ['Saved', 'Seen', 'Suggested'] as const) {
      expect(await style(name)).toEqual({ ...search, fontSize });
      const box = await tab(page, name).boundingBox();
      expect(box!.x).toBeGreaterThanOrEqual(0); expect(box!.x + box!.width).toBeLessThanOrEqual(width);
    }
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
  });
}

test('remove by mouse disappears immediately, is durable across reload, and Search offers Add + again', async ({ page }) => {
  const [first, second] = await seed(page, [0, 1]);
  const held = gate(), entered = gate();
  await page.route('**/api/v1/watchlist', async route => {
    if (route.request().method() !== 'DELETE') return route.continue();
    expect(route.request().postDataJSON()).toEqual({ provider: 'tmdb', provider_id: first.provider_id });
    entered.release(); await held.wait; await route.continue();
  });
  try {
    const row = watchRow(page, first.provider_id), remove = row.getByRole('button', { name: 'Remove' });
    await page.mouse.move(0, 0); await expect(remove).toHaveCSS('opacity', '0');
    await row.hover(); await expect(remove).toHaveCSS('opacity', '1');
    const completed = watchlistResponse(page, 'DELETE');
    await remove.click(); await entered.wait;
    await expect(row).toHaveCount(0);
    await expect(watchRow(page, second.provider_id)).toHaveCount(1);
    held.release();
    const response = await completed;
    expect(response.status()).toBe(204); expect(await response.body()).toHaveLength(0);
  } finally { held.release(); }
  await page.reload(); await expect(rows(page)).toHaveCount(1);
  await expect(watchRow(page, first.provider_id)).toHaveCount(0);
  await backToSearch(page);
  await searchRow(page, 0).hover();
  await expect(searchRow(page, 0).getByRole('button', { name: 'Add +' })).toBeVisible();
  await searchRow(page, 1).hover();
  await expect(searchRow(page, 1).getByRole('status')).toHaveText('Added ✓');
});

test('seen toggle by keyboard moves the row between Saved and Seen with focus on the list, and persists', async ({ page }) => {
  const [movie] = await seed(page, [0]);
  const row = watchRow(page, movie.provider_id);
  const patches: unknown[] = [];
  page.on('request', r => { if (r.url().endsWith('/api/v1/watchlist') && r.method() === 'PATCH') patches.push(r.postDataJSON()); });
  await expect(tab(page, 'Saved')).toHaveAttribute('aria-selected', 'true');
  await page.mouse.move(0, 0);
  const unseen = row.getByRole('button', { name: 'Seen?' });
  await unseen.focus(); await expect(unseen).toHaveCSS('opacity', '1');
  let completed = watchlistResponse(page, 'PATCH');
  await page.keyboard.press('Enter');
  await expect(rows(page)).toHaveCount(0);
  expect(await focusOnListFallback(page)).toBe(true);
  let response = await completed; expect(response.status()).toBe(204); expect(await response.body()).toHaveLength(0);
  await tab(page, 'Seen').click();
  await expect(rows(page)).toHaveCount(1);
  await expect(row.getByRole('button', { name: 'Seen ✓' })).toHaveCount(1);
  await page.reload();
  await expect(tab(page, 'Saved')).toHaveAttribute('aria-selected', 'true');
  await tab(page, 'Seen').click(); await expect(row.getByRole('button', { name: 'Seen ✓' })).toHaveCount(1);
  await page.mouse.move(0, 0); await row.getByRole('button', { name: 'Seen ✓' }).focus();
  completed = watchlistResponse(page, 'PATCH');
  await page.keyboard.press('Enter');
  await expect(rows(page)).toHaveCount(0);
  expect(await focusOnListFallback(page)).toBe(true);
  response = await completed; expect(response.status()).toBe(204);
  expect(patches).toEqual([{ provider: 'tmdb', provider_id: movie.provider_id, seen: true }, { provider: 'tmdb', provider_id: movie.provider_id, seen: false }]);
  await tab(page, 'Saved').click(); await expect(row.getByRole('button', { name: 'Seen?' })).toHaveCount(1);
  await page.reload(); await expect(row.getByRole('button', { name: 'Seen?' })).toHaveCount(1);
  await backToSearch(page);
  await searchRow(page, 0).hover();
  await expect(searchRow(page, 0).getByRole('status')).toHaveText('Added ✓');
  await expect(searchRow(page, 0).getByRole('button', { name: 'Seen?' })).toBeVisible();
});

test('failed Seen? keeps the row on Saved', async ({ page }) => {
  const [movie] = await seed(page, [0]);
  await page.route('**/api/v1/watchlist', route => route.request().method() === 'PATCH'
    ? route.fulfill({ status: 500, headers: { 'Cache-Control': 'no-store' }, body: '' }) : route.continue());
  const row = watchRow(page, movie.provider_id);
  await row.hover();
  const completed = watchlistResponse(page, 'PATCH');
  await row.getByRole('button', { name: 'Seen?' }).click();
  expect((await completed).status()).toBe(500);
  await expect(rows(page)).toHaveCount(1);
  await expect(row.getByRole('button', { name: 'Seen?' })).toHaveCount(1);
  await tab(page, 'Seen').click(); await expect(rows(page)).toHaveCount(0);
});

test('real touch reveals, second tap activates, outside tap dismisses', async ({ browser }) => {
  const context = await browser.newContext({ baseURL: 'http://127.0.0.1:18080', hasTouch: true, viewport: { width: 375, height: 700 } });
  const page = await context.newPage();
  let removals = 0, patches = 0;
  page.on('request', r => {
    if (!r.url().endsWith('/api/v1/watchlist')) return;
    if (r.method() === 'DELETE') removals++;
    if (r.method() === 'PATCH') patches++;
  });
  try {
    const movies = await searchMovies(page);
    for (const index of [0, 1]) {
      for (let attempt = 0; attempt < 5; attempt++) {
        const response = await page.request.post('/api/v1/watchlist', { data: { provider: 'tmdb', provider_id: movies[index].provider_id, seen: false } });
        if (response.status() === 200) break;
        await page.waitForTimeout(500);
      }
    }
    await nav(page, 'Watchlist').tap(); await expect(rows(page)).toHaveCount(2);
    const [firstId, otherId] = await ids(page);
    const first = watchRow(page, firstId), other = watchRow(page, otherId);
    const remove = first.getByRole('button', { name: 'Remove' }), toggle = first.getByRole('button', { name: 'Seen?' });
    const bounds = await remove.boundingBox(); expect(bounds).not.toBeNull();
    // A first tap exactly where the invisible action sits only selects the row.
    await page.touchscreen.tap(bounds!.x + bounds!.width / 2, bounds!.y + bounds!.height / 2);
    await expect(remove).toHaveCSS('opacity', '1'); await expect(toggle).toHaveCSS('opacity', '1');
    expect(removals).toBe(0);
    // A tap on or near the wordmark opens About, so the outside tap lands in empty space below the rows.
    await page.touchscreen.tap(187, 660); await expect(page.getByRole('dialog')).toHaveCount(0);
    await expect(remove).toHaveCSS('opacity', '0');
    const box = await first.boundingBox();
    await page.touchscreen.tap(box!.x + 20, box!.y + 20); await expect(toggle).toHaveCSS('opacity', '1');
    const patched = watchlistResponse(page, 'PATCH'); await toggle.tap(); expect((await patched).status()).toBe(204);
    // Seen? takes the row off Saved; it now lives on Seen.
    await expect(rows(page)).toHaveCount(1); expect(patches).toBe(1);
    await other.getByTestId('movie-search-metadata').tap(); await expect(other.getByRole('button', { name: 'Remove' })).toHaveCSS('opacity', '1');
    const deleted = watchlistResponse(page, 'DELETE'); await other.getByRole('button', { name: 'Remove' }).tap();
    expect((await deleted).status()).toBe(204);
    await expect(other).toHaveCount(0); expect(removals).toBe(1);
  } finally { await context.close(); }
});

test('failed remove restores the row', async ({ page }) => {
  const saved = await seed(page, [0, 1]);
  const order = newestFirst(saved);
  await page.route('**/api/v1/watchlist', route => route.request().method() === 'DELETE'
    ? route.fulfill({ status: 500, headers: { 'Cache-Control': 'no-store' }, body: '' }) : route.continue());
  const row = watchRow(page, order[0]);
  await row.hover();
  const completed = watchlistResponse(page, 'DELETE');
  await row.getByRole('button', { name: 'Remove' }).click();
  expect((await completed).status()).toBe(500);
  await expect(rows(page)).toHaveCount(2);
  expect(await ids(page)).toEqual(order);
});

test('removing the last movie leaves the blank screen with focus on the list', async ({ page }) => {
  const [movie] = await seed(page, [0]);
  await page.mouse.move(0, 0);
  await watchRow(page, movie.provider_id).getByRole('button', { name: 'Remove' }).focus();
  const completed = watchlistResponse(page, 'DELETE');
  await page.keyboard.press('Enter');
  await expect(rows(page)).toHaveCount(0);
  expect(await focusOnListFallback(page)).toBe(true);
  expect((await completed).status()).toBe(204);
  await expect(page.getByRole('progressbar')).toHaveCount(0);
  // Search stays mounted off screen; only what is visible counts. The Seen tab label is the one match.
  await expect(page.getByText(/loading|no movies|empty|try again|error|remove|seen/i).filter({ visible: true })).toHaveText(['Seen']);
  await expect(page.getByRole('tab', { name: 'Seen', exact: true })).toBeVisible();
  await page.reload(); await expect(rows(page)).toHaveCount(0);
});

test('revealed actions overlay a row without resizing it or blocking the text beneath their fade', async ({ page }) => {
  const errors: Error[] = [];
  page.on('pageerror', error => errors.push(error));
  const [movie] = await seed(page, [0]);
  const row = watchRow(page, movie.provider_id);
  await page.mouse.move(0, 0);
  const before = (await row.boundingBox())!.height;
  await row.hover();
  const seen = row.getByRole('button', { name: 'Seen?' });
  await expect(seen).toBeVisible();
  expect((await row.boundingBox())!.height).toBe(before);
  // The metadata line runs under the fade; a click there must land on the text, not the backdrop.
  const backdrop = (await row.getByTestId('action-backdrop').boundingBox())!;
  const metadata = row.getByTestId('movie-search-metadata');
  const text = (await metadata.boundingBox())!;
  expect(text.x + text.width).toBeGreaterThan(backdrop.x + 10);
  await metadata.click({ position: { x: backdrop.x - text.x + 10, y: text.height / 2 } });
  await expect(page.getByRole('dialog')).toHaveCount(0);
  const completed = watchlistResponse(page, 'PATCH');
  await seen.click();
  expect((await completed).status()).toBe(204);
  expect(errors).toEqual([]);
});

import { test, expect, type Page } from '@playwright/test';
import { controlMovies as control, openMovies as open, saveFromSearch as save, searchInput as input, searchRow as row, watchlistResponse } from '../support/movies.ts';
import { gate } from '../support/timeline.ts';
import { fillWatchlist } from '../support/caps.ts';

const ABOUT_TIME = 122906, LAST_OF_FIRST_SEARCH = 1624269;
async function search(page: Page, query = 'About Time') {
  await input(page).fill(query); await input(page).press('Enter');
  await expect(row(page)).toBeVisible();
}
/** Waits for the background movie write by saving a sacrificial movie from the same batch. */
async function persisted(page: Page, providerId = LAST_OF_FIRST_SEARCH) {
  await expect.poll(async () => (await page.request.post('/api/v1/watchlist', { data: { provider: 'tmdb', provider_id: providerId, seen: false } })).status(),
    { timeout: 10000 }).toBe(200);
}
async function statuses(page: Page, index: number) {
  await row(page, index).hover();
  return row(page, index).getByRole('status').allInnerTexts();
}
test.beforeEach(async ({ request }) => { await control(request); });

test('add then seen by mouse survives reload and is read through the profile', async ({ page }) => {
  await open(page); await search(page);
  await save(page, 0, 'Add +');
  await expect(row(page).getByRole('status')).toHaveText('Added ✓');
  await expect(row(page).getByRole('button', { name: 'Seen?' })).toBeVisible();
  await expect(row(page).getByRole('button', { name: 'Add +' })).toHaveCount(0);
  await save(page, 0, 'Seen?');
  expect(await statuses(page, 0)).toEqual(['Added ✓', 'Seen ✓']);
  await expect(row(page).getByRole('button')).toHaveCount(0);
  const reloaded = page.waitForResponse(r => r.url().endsWith('/api/v1/profile'));
  await page.reload(); await page.getByRole('tab', { name: 'Movies' }).click();
  const profile = await (await reloaded).json();
  expect(profile.watchlist.movies).toEqual([expect.objectContaining({ provider: 'tmdb', provider_id: ABOUT_TIME, title: 'About Time', seen: true })]);
  expect(profile.watchlist.limit).toBe(100);
  await search(page);
  await expect.poll(() => statuses(page, 0)).toEqual(['Added ✓', 'Seen ✓']);
  await expect(row(page, 1).getByRole('button', { name: 'Add +' })).toHaveCount(1);
});

test('seen on an unsaved movie shows Added and Seen ✓ immediately', async ({ page }) => {
  await open(page); await search(page); await persisted(page);
  await row(page).hover();
  const held = gate();
  await page.route('**/api/v1/watchlist', async route => { await held.wait; await route.continue(); });
  const completed = watchlistResponse(page, 'POST');
  await row(page).getByRole('button', { name: 'Seen?' }).click();
  // Optimistic: both labels change before the server answers.
  await expect(row(page).getByRole('status')).toHaveText(['Added ✓', 'Seen ✓']);
  held.release();
  const response = await completed; expect(response.status()).toBe(200);
  expect((await response.json()).movies).toContainEqual(expect.objectContaining({ provider_id: ABOUT_TIME, seen: true }));
  await expect(row(page).getByRole('status')).toHaveText(['Added ✓', 'Seen ✓']);
});

test('keyboard Tab reaches both actions and Enter saves', async ({ page }) => {
  await open(page); await search(page); await persisted(page);
  await page.mouse.move(0, 0); await input(page).focus();
  const add = row(page).getByRole('button', { name: 'Add +' });
  // Input → Clear search → Search → the first row's action.
  await page.keyboard.press('Tab'); await page.keyboard.press('Tab'); await page.keyboard.press('Tab');
  await expect(add).toBeFocused(); await expect(add).toBeVisible();
  await expect(row(page).getByRole('button', { name: 'Seen?' })).toBeVisible();
  let completed = watchlistResponse(page, 'POST');
  await page.keyboard.press('Enter');
  expect((await completed).status()).toBe(200);
  await expect(row(page).getByRole('status')).toHaveText('Added ✓');
  const seen = row(page).getByRole('button', { name: 'Seen?' });
  await page.keyboard.press('Tab');
  await expect(seen).toBeFocused();
  completed = watchlistResponse(page, 'POST');
  await page.keyboard.press('Enter');
  expect((await completed).status()).toBe(200);
  await expect(row(page).getByRole('status')).toHaveText(['Added ✓', 'Seen ✓']);
});

test('touch first tap reveals and second tap saves', async ({ browser }) => {
  const context = await browser.newContext({ baseURL: 'http://127.0.0.1:18080', hasTouch: true, viewport: { width: 375, height: 700 } });
  const page = await context.newPage();
  let count = 0;
  page.on('request', r => { if (r.url().endsWith('/api/v1/watchlist') && r.method() === 'POST') count++; });
  try {
    await open(page); await search(page); await persisted(page);
    const before = count;
    const add = row(page).getByRole('button', { name: 'Add +' });
    const box = await add.boundingBox(); expect(box).not.toBeNull();
    // A first tap exactly where the invisible action sits must only select.
    await page.touchscreen.tap(box!.x + box!.width / 2, box!.y + box!.height / 2);
    await expect(add).toBeVisible(); await expect(row(page).getByRole('button', { name: 'Seen?' })).toBeVisible();
    expect(count).toBe(before);
    const completed = watchlistResponse(page, 'POST');
    await add.tap(); expect((await completed).status()).toBe(200); expect(count).toBe(before + 1);
    await expect(row(page).getByRole('status')).toHaveText('Added ✓');
  } finally { await context.close(); }
});

test('touch tap on the selected movie hides its actions; taps on its actions do not', async ({ browser }) => {
  const context = await browser.newContext({ baseURL: 'http://127.0.0.1:18080', hasTouch: true, viewport: { width: 375, height: 700 } });
  const page = await context.newPage();
  let count = 0;
  page.on('request', r => { if (r.url().endsWith('/api/v1/watchlist') && r.method() === 'POST') count++; });
  try {
    await open(page); await search(page); await persisted(page);
    const before = count;
    const add = row(page).getByRole('button', { name: 'Add +' }), seen = row(page).getByRole('button', { name: 'Seen?' });
    const box = await row(page).boundingBox(); expect(box).not.toBeNull();
    const tapRow = () => page.touchscreen.tap(box!.x + 20, box!.y + 20);
    await tapRow(); await expect(add).toHaveCSS('opacity', '1');
    await tapRow(); await expect(add).toHaveCSS('opacity', '0');
    await tapRow(); await expect(add).toHaveCSS('opacity', '1');
    const completed = watchlistResponse(page, 'POST');
    await add.tap(); expect((await completed).status()).toBe(200);
    const status = row(page).getByRole('status');
    await expect(status).toHaveText('Added ✓'); await expect(seen).toHaveCSS('opacity', '1');
    await status.tap(); await expect(seen).toHaveCSS('opacity', '1');
    // The fade beside the buttons passes taps through to the row.
    const backdrop = await row(page).getByTestId('action-backdrop').boundingBox(); expect(backdrop).not.toBeNull();
    await page.touchscreen.tap(backdrop!.x + 10, backdrop!.y + backdrop!.height / 2);
    await expect(seen).toHaveCSS('opacity', '0');
    expect(count).toBe(before + 1);
  } finally { await context.close(); }
});

test('missing movie rolls back without a profile read', async ({ page }) => {
  let reads = 0;
  page.on('request', r => { if (r.url().endsWith('/api/v1/profile') && r.method() === 'GET') reads++; });
  await page.route('**/api/v1/movies/search*', route => route.fulfill({ json: { query: 'Absent', movies: [
    { provider: 'tmdb', provider_id: Number.MAX_SAFE_INTEGER, title: 'Absent Movie', release_date: null, poster_image_url: null, overview: null },
  ] } }));
  await open(page); await search(page, 'Absent');
  await row(page).hover();
  const before = reads, completed = watchlistResponse(page, 'POST');
  await row(page).getByRole('button', { name: 'Add +' }).click();
  const response = await completed;
  expect(response.status()).toBe(500); expect(await response.text()).toBe('');
  await expect(row(page).getByRole('button', { name: 'Add +' })).toBeVisible();
  await expect(row(page).getByRole('button', { name: 'Seen?' })).toBeVisible();
  await expect(row(page).getByRole('status')).toHaveCount(0);
  await page.waitForTimeout(300);
  expect(reads).toBe(before);
});

test('at the cap unsaved rows offer nothing and a saved unseen row still offers Seen?', async ({ page, request }) => {
  await open(page); await search(page); await persisted(page);
  await fillWatchlist(page, request, 99);
  // About Time is catalogued with the first search, so only the cap can refuse it.
  const over = await page.request.post('/api/v1/watchlist', { data: { provider: 'tmdb', provider_id: ABOUT_TIME, seen: false } });
  expect(over.status()).toBe(500);
  // The search results already rendered still reflect the old profile; a fresh load reads the cap.
  await open(page); await search(page);
  await row(page, 0).hover();
  await expect(row(page, 0).getByText('About Time')).toBeVisible();
  await expect(row(page, 0).getByRole('button')).toHaveCount(0);
  await expect(row(page, 0).getByRole('status')).toHaveCount(0);
  await row(page, 6).hover();
  await expect(row(page, 6).getByRole('status')).toHaveText('Added ✓');
  const completed = watchlistResponse(page, 'POST');
  await row(page, 6).getByRole('button', { name: 'Seen?' }).click();
  expect((await completed).status()).toBe(200);
  await expect(row(page, 6).getByRole('status')).toHaveText(['Added ✓', 'Seen ✓']);
});

test('startup reads the profile exactly once and never GETs following', async ({ page }) => {
  let profileReads = 0, followingReads = 0;
  page.on('request', r => {
    if (r.method() !== 'GET') return;
    if (r.url().endsWith('/api/v1/profile')) profileReads++;
    if (r.url().endsWith('/api/v1/following')) followingReads++;
  });
  const loaded = page.waitForResponse(r => r.url().endsWith('/api/v1/profile'));
  await page.goto('/');
  expect((await loaded).status()).toBe(200);
  await page.waitForLoadState('networkidle');
  expect(profileReads).toBe(1);
  expect(followingReads).toBe(0);
});

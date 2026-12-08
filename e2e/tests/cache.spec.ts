import { test, expect } from '@playwright/test';

test.beforeEach(async ({ request }) => { await request.post('http://127.0.0.1:18081/__control', { data: { scenarios: {} } }); });
async function counts(request: import('@playwright/test').APIRequestContext) { return (await (await request.get('http://127.0.0.1:18081/__counts')).json()).total as number; }
async function search(page: import('@playwright/test').Page) {
  await page.getByRole('textbox', {name:'Search people'}).fill('Tom');
  const completed = page.waitForResponse(r => r.url().includes('/people/search?'));
  await page.getByRole('button', {name:'Search', exact:true}).click();
  const response = await completed;
  await expect(page.getByText('Tom Skerritt', {exact:true})).toBeVisible();
  return response;
}

test('test_real_browser_private_cache_reuse', async ({ page, context, request }) => {
  // This fresh context has no request routing, HAR replay, service workers or cache mocks.
  let bootstraps = 0;
  page.on('request', request => { if (request.url().endsWith('/guest-session')) bootstraps++; });
  await page.goto('/');
  const first = await search(page);
  expect(first.headers()['cache-control']).toBe('private, max-age=300');
  expect(first.headers()['vary'] ?? '').not.toMatch(/cookie/i);
  await search(page);
  expect(await counts(request)).toBe(1); expect(bootstraps).toBe(1);
  const before = (await context.cookies()).find(cookie => cookie.name === 'lumiere_guest')?.value;
  await context.clearCookies();
  await page.evaluate(async () => { const result = await fetch('/api/v1/guest-session', { method: 'POST', credentials: 'same-origin' }); if (!result.ok) throw new Error('bootstrap failed'); });
  const after = (await context.cookies()).find(cookie => cookie.name === 'lumiere_guest')?.value;
  expect(after).toBeDefined(); expect(after).not.toBe(before);
  await search(page);
  expect(await counts(request)).toBe(1); expect(bootstraps).toBe(2);
});

test('test_cache_expires_after_10_seconds @cache-expiry', async ({ page, request }) => {
  test.setTimeout(40000);
  await page.goto('/'); const first = await search(page);
  expect(first.headers()['cache-control']).toBe('private, max-age=10');
  expect(await counts(request)).toBe(1);
  await search(page);
  expect(await counts(request)).toBe(1);
  await new Promise(resolve => setTimeout(resolve, 12000));
  await search(page); expect(await counts(request)).toBe(2);
});

test('following overlay reflects saved identities over real cached search results', async ({ page, request }) => {
  // No routing: Chromium's actual private HTTP cache remains enabled.
  await page.goto('/'); await search(page);
  const row = page.getByTestId('search-result-0');
  for (let attempt = 0; attempt < 5; attempt++) {
    await row.hover();
    const completed = page.waitForResponse(r => r.url().endsWith('/following') && r.request().method() === 'POST');
    await row.getByRole('button', { name: 'Follow +' }).click();
    if ((await completed).status() === 200) break;
    await expect(row.getByRole('button', { name: 'Follow +' })).toBeVisible();
  }
  await expect(row.getByRole('status')).toBeVisible();
  await search(page); await row.hover();
  await expect(row.getByRole('status')).toBeVisible();
  expect(await counts(request)).toBe(1);
});

async function movieCounts(request: import('@playwright/test').APIRequestContext) { return (await (await request.get('http://127.0.0.1:18081/__counts')).json()).movieTotal as number; }
async function movieSearch(page: import('@playwright/test').Page, query = 'About Time') {
  await page.getByRole('textbox', { name: 'Search movies' }).fill(query);
  const completed = page.waitForResponse(r => r.url().includes('/movies/search?'));
  await page.getByRole('button', { name: 'Search', exact: true }).click();
  const response = await completed;
  await expect(page.getByTestId('movie-search-result-0')).toBeVisible();
  return response;
}
test('test_movie_real_browser_private_cache_reuse', async ({ page, request }) => {
  await page.goto('/'); await page.getByRole('tab', { name: 'Movies' }).click();
  const first = await movieSearch(page); expect(first.headers()['cache-control']).toBe('private, max-age=300');
  expect(first.headers()['vary'] ?? '').not.toMatch(/cookie/i);
  await movieSearch(page); expect(await movieCounts(request)).toBe(1);
});
test('movie cache expires after 10 seconds @cache-expiry', async ({ page, request }) => {
  test.setTimeout(40000);
  await page.goto('/'); await page.getByRole('tab', { name: 'Movies' }).click();
  const first = await movieSearch(page); expect(first.headers()['cache-control']).toBe('private, max-age=10');
  await movieSearch(page); expect(await movieCounts(request)).toBe(1);
  await new Promise(resolve => setTimeout(resolve, 12000));
  await movieSearch(page); expect(await movieCounts(request)).toBe(2);
});
test('test_identical_people_movie_query_uses_independent_routes_and_caches', async ({ page, request }) => {
  await page.goto('/'); await search(page); await search(page);
  await page.getByRole('tab', { name: 'Movies' }).click(); await movieSearch(page, 'Tom'); await movieSearch(page, 'Tom');
  expect(await counts(request)).toBe(1); expect(await movieCounts(request)).toBe(1);
});

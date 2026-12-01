import { test, expect, type Page, type APIRequestContext } from '@playwright/test';
const input = (page: Page) => page.getByRole('textbox', { name: 'Search movies' });
const row = (page: Page, i = 0) => page.getByTestId('movie-search-result-' + i);
async function control(request: APIRequestContext, movieScenarios = {}) { await request.post('http://127.0.0.1:18081/__control', { data: { movieScenarios } }); }
async function counts(request: APIRequestContext) { return (await request.get('http://127.0.0.1:18081/__counts')).json(); }
async function open(page: Page) { await page.goto('/'); await page.getByRole('tab', { name: 'Movies' }).click(); }
test.beforeEach(async ({ request }) => { await control(request); });

test('movie fixture order, explicit Enter/icon, paste and optional poster', async ({ page, request }) => {
  await open(page);
  await input(page).evaluate((node: HTMLInputElement) => {
    node.dispatchEvent(new ClipboardEvent('paste', { bubbles: true }));
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!;
    setter.call(node, 'About Time'); node.dispatchEvent(new Event('input', { bubbles: true }));
  });
  await expect(input(page)).toHaveValue('About Time'); expect((await counts(request)).movieTotal).toBe(0);
  const finished = page.waitForResponse(r => r.url().includes('/movies/search?'));
  await input(page).press('Enter');
  const response = await finished;
  expect(response.status()).toBe(200); expect(response.headers()['cache-control']).toBe('private, max-age=300');
  const body = await response.json();
  expect(body.movies.map((m: { provider_id: number }) => m.provider_id)).toEqual([122906, 593954, 22494, 1839678, 763957, 1360882, 1624269]);
  await expect(row(page, 0)).toContainText('2013'); await expect(row(page, 1)).toContainText('1962');
  await expect(row(page, 5).getByTestId('movie-search-poster-placeholder')).toBeVisible();
  await expect(input(page)).toBeFocused();
  await expect(page.getByRole('tabpanel', { name: 'Movies' }).getByText('Example searches:')).toHaveCount(0);
  // F005 adds only Add +/Seen? row actions; no other movie actions exist.
  await expect(page.getByRole('button', { name: /Watchlist|Play|Details|Attach/ })).toHaveCount(0);
  await expect(row(page, 0).getByRole('button')).toHaveText(['Add +', 'Seen?']);
  await expect(page.getByText(/movie list note|Attach photo/)).toHaveCount(0);
  await input(page).fill('Second title'); await page.getByRole('button', { name: 'Search', exact: true }).click();
  await expect.poll(async () => (await counts(request)).movieTotal).toBe(2);
});

for (const kind of ['empty', 'failure']) test('movie silent ' + kind, async ({ page, request }) => {
  await control(request, { [kind]: { empty: kind === 'empty', status: kind === 'failure' ? 503 : 200, delayMs: 300 } });
  await open(page); await input(page).fill(kind);
  const finished = page.waitForResponse(r => r.url().includes('/movies/search?'));
  await input(page).press('Enter');
  await expect(page.getByText('Type a movie title')).toBeVisible();
  const response = await finished; expect(response.status()).toBe(kind === 'empty' ? 200 : 500);
  expect(response.headers()['cache-control']).toBe(kind === 'empty' ? 'private, max-age=300' : 'no-store');
  await expect(page.getByRole('button', { name: 'Search', exact: true })).toHaveAttribute('aria-busy', 'false');
  await expect(row(page)).toHaveCount(0); await expect(page.getByRole('tabpanel', { name: 'Movies' }).getByText('Example searches:')).toHaveCount(0);
  await expect(page.getByText(/no results|try again|error|unavailable/i)).toHaveCount(0);
});

test('movie overlapping submissions and clear ignore late completion', async ({ page, request }) => {
  await control(request, { A: { delayMs: 1200, prefix: 'A ' }, B: { prefix: 'B ' }, C: { delayMs: 800, prefix: 'C ' } });
  await open(page); await input(page).fill('A'); await input(page).press('Enter');
  await expect.poll(async () => (await counts(request)).movieTotal).toBe(1);
  await input(page).press('Enter'); expect((await counts(request)).movieTotal).toBe(1);
  await input(page).fill('B'); await page.getByRole('button', { name: 'Search', exact: true }).click();
  await expect(row(page)).toContainText('B About Time');
  await expect.poll(async () => (await counts(request)).movieCompleted).toBe(2);
  await expect(row(page)).toContainText('B About Time');
  await input(page).fill('C'); await input(page).press('Enter');
  await expect.poll(async () => (await counts(request)).movieTotal).toBe(3);
  await input(page).fill(''); await expect(page.getByText('Type a movie title')).toBeVisible();
  await expect.poll(async () => (await counts(request)).movieCompleted).toBe(3);
  await expect(row(page)).toHaveCount(0);
});

test('movie Unicode query and codepoint limits', async ({ page, request }) => {
  await open(page);
  for (const query of ["Timothée O'Neil & 李😀", '😀'.repeat(200)]) {
    await input(page).fill(query); const finished = page.waitForResponse(r => r.url().includes('/movies/search?'));
    await input(page).press('Enter'); const response = await finished;
    expect(response.status()).toBe(200); expect(new URL(response.url()).searchParams.get('query')).toBe(query);
    await expect(row(page)).toBeVisible();
  }
  await input(page).fill('😀'.repeat(201)); await input(page).press('Enter');
  await expect(row(page)).toHaveCount(0); expect((await counts(request)).movieTotal).toBe(2);
});

for (const width of [375, 1280]) test('movie duplicates, long titles and actual ellipsis at ' + width, async ({ page, request }) => {
  const title = 'A very long distinguishing movie title '.repeat(8);
  await control(request, { Layout: { results: [
    { id: 1, title, release_date: '2013-01-01', overview: 'First line\n second line ' + 'complete overview '.repeat(100) },
    { id: 1, title: 'Duplicate second', overview: 'Only overview' },
    { id: 2, title: 'Only year', release_date: '1962-01-01' }, { id: 3, title: 'No metadata' },
  ] } });
  await page.setViewportSize({ width, height: 900 }); await open(page);
  await input(page).fill('Layout'); await input(page).press('Enter');
  await expect(row(page)).toContainText(title.trim()); await expect(row(page, 1)).toContainText('Duplicate second');
  await expect(row(page, 1).getByTestId('movie-search-metadata')).toHaveText('Only overview');
  await expect(row(page, 2).getByTestId('movie-search-metadata')).toHaveText('1962');
  await expect(row(page, 3).getByTestId('movie-search-metadata')).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
  const metadata = row(page).getByTestId('movie-search-metadata');
  const metrics = await metadata.evaluate(node => { const css = getComputedStyle(node); return { overflow: css.overflow, ellipsis: css.textOverflow, whiteSpace: css.whiteSpace, width: node.clientWidth, content: node.scrollWidth, height: node.clientHeight, line: parseFloat(css.lineHeight) }; });
  expect(metrics.overflow).toBe('hidden'); expect(metrics.ellipsis).toBe('ellipsis'); expect(metrics.whiteSpace).toBe('nowrap');
  expect(metrics.content).toBeGreaterThan(metrics.width); expect(metrics.height).toBeLessThanOrEqual(metrics.line + 1);
  const heading = row(page).getByText(title.trim(), { exact: true });
  expect(await heading.evaluate(node => node.clientHeight > parseFloat(getComputedStyle(node).fontSize) * 2)).toBe(true);
});

test('unusable Unicode titles cannot hide later valid movies', async ({ page, request }) => {
  await control(request, { UnicodeTitle: { results: [
    { id: 99, title: '\ufeff' }, { id: 98, title: ' \ufeff \ufeff ' },
    ...Array.from({ length: 8 }, (_, i) => ({ id: i + 1, title: i === 0 ? '\ufeff Valid 1 \ufeff' : 'Valid ' + (i + 1) })),
  ] } });
  await open(page); await input(page).fill('UnicodeTitle');
  const completed = page.waitForResponse(r => r.url().includes('/movies/search?'));
  await input(page).press('Enter');
  const response = await completed; expect(response.status()).toBe(200);
  expect((await response.json()).movies.map((movie: { provider_id: number }) => movie.provider_id)).toEqual([1, 2, 3, 4, 5, 6, 7]);
  for (let i = 0; i < 7; i++) await expect(row(page, i)).toContainText('Valid ' + (i + 1));
});

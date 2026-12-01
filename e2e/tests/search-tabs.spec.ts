import { test, expect, type Page, type APIRequestContext } from '@playwright/test';
import { gate, nav } from '../support/timeline.ts';
import { profileJson } from '../support/profile.ts';
const tab = (page: Page, name: string) => page.getByRole('tab', { name });
const people = (page: Page) => page.getByRole('textbox', { name: 'Search people' });
const movies = (page: Page) => page.getByRole('textbox', { name: 'Search movies' });
async function counts(request: APIRequestContext) { return (await request.get('http://127.0.0.1:18081/__counts')).json(); }
test.beforeEach(async ({ request }) => { await request.post('http://127.0.0.1:18081/__control', { data: {} }); });

test('default, keyboard tabs, panel associations, focus exclusion and reload', async ({ page }) => {
  await page.goto('/'); await expect(tab(page, 'Cast & Crew')).toHaveAttribute('aria-selected', 'true');
  await expect(page.getByRole('tablist')).toHaveCount(1);
  await tab(page, 'Cast & Crew').focus(); await page.keyboard.press('ArrowRight');
  await expect(tab(page, 'Movies')).toBeFocused(); await expect(tab(page, 'Movies')).toHaveAttribute('aria-selected', 'true');
  await expect(people(page)).toBeHidden(); await expect(movies(page)).toBeVisible();
  await expect(tab(page, 'Movies')).toHaveAttribute('aria-controls', 'search-panel-movies');
  await expect(page.locator('#search-panel-people')).toHaveAttribute('aria-hidden', 'true');
  await page.keyboard.press('Tab'); await expect(movies(page)).toBeFocused();
  await tab(page, 'Movies').focus(); await page.keyboard.press('Home'); await expect(tab(page, 'Cast & Crew')).toBeFocused();
  await page.keyboard.press('End'); await expect(tab(page, 'Movies')).toBeFocused();
  await page.keyboard.press('ArrowLeft'); await expect(tab(page, 'Cast & Crew')).toBeFocused();
  await tab(page, 'Movies').focus(); await page.keyboard.press('Space');
  await expect(tab(page, 'Movies')).toHaveAttribute('aria-selected', 'true');
  await tab(page, 'Cast & Crew').focus(); await page.keyboard.press('Enter');
  await expect(tab(page, 'Cast & Crew')).toHaveAttribute('aria-selected', 'true');
  await tab(page, 'Movies').click();
  await expect(tab(page, 'Movies')).toHaveAttribute('aria-selected', 'true');
  await movies(page).fill('Draft'); await page.reload();
  await expect(tab(page, 'Cast & Crew')).toHaveAttribute('aria-selected', 'true');
  await tab(page, 'Movies').click(); await expect(movies(page)).toHaveValue('');
});

for (const phase of ['completed', 'pending'] as const) test('independent tabs retain ' + phase + ' state across sidebar/history', async ({ page, request }) => {
  await request.post('http://127.0.0.1:18081/__control', { data: { movieScenarios: { Movie: { delayMs: phase === 'pending' ? 1000 : 0 } }, scenarios: { People: { delayMs: 500 } } } });
  await page.goto('/'); await people(page).evaluate(node => node.setAttribute('data-pane-instance', 'people'));
  await people(page).fill('People'); await people(page).press('Enter');
  await tab(page, 'Movies').click();
  await movies(page).evaluate(node => node.setAttribute('data-pane-instance', 'movies'));
  await movies(page).fill('Movie'); await movies(page).press('Enter');
  if (phase === 'completed') await expect(page.getByTestId('movie-search-result-0')).toBeVisible();
  await movies(page).fill('Movie revised');
  await nav(page, 'Following').click();
  await expect.poll(async () => (await counts(request)).movieCompleted).toBe(1);
  await expect.poll(async () => (await counts(request)).completed).toBe(1);
  await nav(page, 'Search').click();
  await expect(tab(page, 'Movies')).toHaveAttribute('aria-selected', 'true');
  await expect(movies(page)).toHaveValue('Movie revised'); await expect(movies(page)).toHaveAttribute('data-pane-instance', 'movies');
  await expect(page.getByTestId('movie-search-result-0')).toBeVisible();
  await tab(page, 'Cast & Crew').click(); await expect(people(page)).toHaveAttribute('data-pane-instance', 'people');
  await expect(people(page)).toHaveValue('People'); await expect(page.getByTestId('search-result-0')).toContainText('Tom Skerritt');
  await tab(page, 'Movies').click(); await movies(page).fill('');
  await tab(page, 'Cast & Crew').click(); await expect(page.getByTestId('search-result-0')).toBeVisible();
  await tab(page, 'Movies').click();
  await page.goBack(); await expect(page).toHaveURL(/\/following$/); await page.goForward();
  await expect(tab(page, 'Movies')).toHaveAttribute('aria-selected', 'true');
  expect((await counts(request)).total).toBe(1); expect((await counts(request)).movieTotal).toBe(1);
});

test('test_background_follow_cannot_restore_focus_in_hidden_people_pane', async ({ page, request }) => {
  const completion = gate(); let followingStarted = false;
  await page.route('**/api/v1/profile', route => route.fulfill({ json: profileJson() }));
  await page.route('**/api/v1/following', async route => {
    if (route.request().method() === 'POST') { followingStarted = true; await completion.wait; await route.fulfill({ status: 500, body: '' }); }
    else await route.continue();
  });
  try {
    await page.goto('/'); await people(page).fill('Focus'); await people(page).press('Enter');
    const row = page.getByTestId('search-result-0'); await expect(row).toBeVisible();
    const action = row.getByRole('button', { name: 'Follow +' }); await action.focus(); await action.press('Enter');
    await expect.poll(() => followingStarted).toBe(true);
    await tab(page, 'Movies').click();
    await page.evaluate(() => {
      const original = HTMLElement.prototype.focus;
      (window as unknown as { hiddenFocus: string[] }).hiddenFocus = [];
      HTMLElement.prototype.focus = function (...args) {
        if (this.closest('#search-panel-people')) (window as unknown as { hiddenFocus: string[] }).hiddenFocus.push(this.tagName);
        return original.apply(this, args);
      };
      (document.activeElement as HTMLElement)?.blur();
    });
    completion.release();
    await expect(row.getByRole('button', { name: 'Follow +', includeHidden: true })).toHaveCount(1);
    expect(await page.evaluate(() => (window as unknown as { hiddenFocus: string[] }).hiddenFocus)).toEqual([]);
    await expect(tab(page, 'Movies')).toHaveAttribute('aria-selected', 'true');
    await tab(page, 'Cast & Crew').click();
    expect(await action.evaluate(node => getComputedStyle(node).opacity)).toBe('0');
    expect((await counts(request)).total).toBe(1);
  } finally { completion.release(); }
});

test('touch selection resets on tab departure while following remains', async ({ page }) => {
  await page.route('**/api/v1/profile', route => route.fulfill({ json: profileJson() }));
  await page.goto('/'); await people(page).fill('Touch'); await people(page).press('Enter');
  const row = page.getByTestId('search-result-0'); await expect(row).toBeVisible();
  const send = async (type: string) => row.getByText('Tom Skerritt', { exact: true }).dispatchEvent(type, { pointerType: 'touch', pointerId: 1, clientX: 10, clientY: 10 });
  await send('pointerdown'); await send('pointerup');
  const action = row.getByRole('button', { name: 'Follow +' }); expect(await action.evaluate(node => getComputedStyle(node).opacity)).toBe('1');
  await tab(page, 'Movies').click(); await tab(page, 'Cast & Crew').click();
  expect(await action.evaluate(node => getComputedStyle(node).opacity)).toBe('0');
});

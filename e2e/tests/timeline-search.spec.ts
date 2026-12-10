import { expect, test, type Page } from '@playwright/test';

import {
  embeddingAxes, embeddingCounts, enter, filmography, follow, hydrated, movies, nav, posters, prepare,
  region, searchable, settledLayout, staysAt, timelinePath, topOf, visibleAnchor, wheel, type Movie,
} from '../support/timeline.ts';

test.use({ bypassCSP: true });

const QUERY = 'a pilot trains a team for one last mission';
const AXES = { pilot: 0 };

// Matching movies mention a pilot; every other overview gets the fixture's orthogonal axis.
function storyline(base: number, count: number, matchEvery: number): Movie[] {
  return movies(base, count, 0).map((film, index) => index % matchEvery === 0
    ? { ...film, title: 'Match ' + film.id, overview: 'A retired pilot ' + film.id + ' trains recruits.' }
    : { ...film, title: 'Other ' + film.id, overview: 'A baker ' + film.id + ' opens a shop.' });
}

const field = (page: Page) => page.getByLabel('Search timeline');
const headings = (page: Page) => region(page).getByRole('heading');

function timelineResponse(page: Page, predicate: (params: URLSearchParams) => boolean) {
  return page.waitForResponse(response => {
    const url = new URL(response.url());
    return url.pathname === timelinePath && predicate(url.searchParams);
  });
}

async function search(page: Page, text: string) {
  const response = timelineResponse(page, params => params.get('q') === text && !params.has('cursor'));
  await field(page).fill(text);
  await field(page).press('Enter');
  expect((await response).status()).toBe(200);
  await settledLayout(page);
}

async function onlyMatches(page: Page) {
  await expect(headings(page).first()).toBeVisible();
  const titles = await headings(page).allTextContents();
  expect(titles.length).toBeGreaterThan(0);
  expect(titles.filter(title => !title.startsWith('Match '))).toEqual([]);
}

test('search filters the timeline, scrolls to the top and pages without re-embedding the query', async ({ page }) => {
  const person = 1136406;
  const films = storyline(61000, 50, 2);
  // movies() lists films oldest first, so the newest match is the last one.
  const matches = films.filter(film => film.title.startsWith('Match '));
  const [oldest, newest] = [matches[0], matches.at(-1)!];
  await posters(page);
  await prepare(page, { [person]: filmography(person, films) }, embeddingAxes(AXES));
  await follow(page, person);
  await hydrated(page, 1, 50, false);
  await searchable(page, QUERY, matches.length);

  await enter(page);
  await wheel(page, 900);
  await settledLayout(page);
  expect(await region(page).evaluate(node => node.scrollTop)).toBeGreaterThan(0);

  await search(page, QUERY);
  await onlyMatches(page);
  await expect(headings(page).filter({ hasText: newest.title })).toBeVisible();
  expect(await region(page).evaluate(node => node.scrollTop)).toBe(0);

  const before = (await embeddingCounts(page)).embeddingsTotal;
  const older = timelineResponse(page, params => params.get('q') === QUERY && params.get('direction') === 'older');
  for (let step = 0; step < 6; step++) await wheel(page, 1500);
  expect((await older).status()).toBe(200);
  await expect(headings(page).filter({ hasText: oldest.title })).toHaveCount(1);
  await onlyMatches(page);
  expect((await embeddingCounts(page)).embeddingsTotal - before).toBe(0);
});

test('clear returns to the pre-search position; a tab return inside a search keeps its place in the results', async ({ page }) => {
  const person = 2207;
  const films = storyline(64000, 50, 2);
  await posters(page);
  await prepare(page, { [person]: filmography(person, films) }, embeddingAxes(AXES));
  await follow(page, person);
  await hydrated(page, 1, 50, false);
  await searchable(page, QUERY, 25);

  await enter(page);
  await wheel(page, 900);
  await settledLayout(page);
  const before = await visibleAnchor(page);

  await search(page, QUERY);
  await onlyMatches(page);
  expect(await region(page).evaluate(node => node.scrollTop)).toBe(0);
  await wheel(page, 300);
  await settledLayout(page);
  const inResults = await visibleAnchor(page);

  await nav(page, 'Search').click();
  const returning = timelineResponse(page, params => params.get('q') === QUERY && params.get('anchor_id') === String(inResults.id));
  await nav(page, 'Timeline').click();
  expect((await returning).status()).toBe(200);
  await staysAt(page, inResults.id, inResults.y);
  await expect(field(page)).toHaveValue(QUERY);

  const unfiltered = timelineResponse(page, params => !params.has('q') && params.get('anchor_id') === String(before.id));
  await page.getByRole('button', { name: 'Clear search' }).click();
  expect((await unfiltered).status()).toBe(200);
  await staysAt(page, before.id, before.y);
  await expect(headings(page).filter({ hasText: /^Other / }).first()).toBeVisible();
});

test('clear restores the unfiltered timeline; a search survives tab switches but not reload; a failed embedding is blank', async ({ page }) => {
  const person = 31;
  const films = storyline(63000, 12, 3);
  await posters(page);
  await prepare(page, { [person]: filmography(person, films) }, embeddingAxes(AXES, ['doomed']));
  await follow(page, person);
  await hydrated(page, 1, 12, false);
  await searchable(page, QUERY, 4);
  await enter(page);
  await expect(headings(page).filter({ hasText: /^Other / }).first()).toBeVisible();

  await search(page, QUERY);
  await onlyMatches(page);
  let unfiltered = timelineResponse(page, params => !params.has('q'));
  await page.getByRole('button', { name: 'Clear search' }).click();
  expect((await unfiltered).status()).toBe(200);
  await expect(field(page)).toHaveValue('');
  await expect(field(page)).toBeFocused();
  await expect(headings(page).filter({ hasText: /^Other / }).first()).toBeVisible();

  await search(page, QUERY);
  await onlyMatches(page);
  unfiltered = timelineResponse(page, params => !params.has('q'));
  await field(page).fill('');
  expect((await unfiltered).status()).toBe(200);
  await expect(headings(page).filter({ hasText: /^Other / }).first()).toBeVisible();

  await search(page, QUERY);
  await nav(page, 'Search').click();
  const returning = timelineResponse(page, params => params.get('q') === QUERY);
  await nav(page, 'Timeline').click();
  expect((await returning).status()).toBe(200);
  await settledLayout(page);
  await expect(field(page)).toHaveValue(QUERY);
  await onlyMatches(page);

  const reloaded = timelineResponse(page, params => !params.has('q'));
  await page.reload();
  expect((await reloaded).status()).toBe(200);
  await expect(field(page)).toHaveValue('');
  await expect(headings(page).filter({ hasText: /^Other / }).first()).toBeVisible();

  const failing = timelineResponse(page, params => params.get('q') === 'a doomed voyage');
  await field(page).fill('a doomed voyage');
  await field(page).press('Enter');
  expect((await failing).status()).toBe(500);
  await expect(headings(page)).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Search', exact: true }).filter({ visible: true })).toBeEnabled();
});

test('the narrow layout reveals the field from its icon, hides it on an outside click and keeps its text', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await prepare(page, {});
  await enter(page);
  const icon = page.getByRole('button', { name: 'Open search' });
  const button = page.getByRole('button', { name: 'Search', exact: true });
  await expect(icon).toBeVisible();
  await expect(field(page)).toBeHidden();
  // The search floats over the list: the list starts at the bar's top, not below it.
  const listTop = await topOf(region(page));
  expect(listTop).toBeLessThanOrEqual(await topOf(icon));

  await icon.click();
  await expect(field(page)).toBeVisible();
  await expect(field(page)).toBeFocused();
  await expect.poll(async () => (await page.getByTestId('timeline-search-field').boundingBox())?.width).toBeGreaterThan(300);
  expect(await topOf(region(page))).toBe(listTop);
  await field(page).fill(QUERY);
  await page.getByRole('button', { name: 'Clear search' }).click();
  await expect(field(page)).toBeVisible();
  await expect(field(page)).toHaveValue('');
  await field(page).fill(QUERY);

  // Beside the floating field, the bar's row still belongs to the list.
  await region(page).click({ position: { x: 4, y: 4 } });
  await expect(field(page)).toBeHidden();
  await expect(icon).toBeVisible();

  await icon.click();
  await expect(field(page)).toHaveValue(QUERY);
  const searched = timelineResponse(page, params => params.get('q') === QUERY);
  await button.click();
  expect((await searched).status()).toBe(200);
  await expect(field(page)).toBeVisible();

  // Keyboard focus leaving the field hides it too.
  await button.focus();
  await page.keyboard.press('Tab');
  await expect(field(page)).toBeHidden();
  await expect(icon).toBeVisible();
});

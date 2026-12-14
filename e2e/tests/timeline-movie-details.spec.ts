import { deflateSync } from 'node:zlib';
import { expect, test, type Locator, type Page } from '@playwright/test';

import { enter, filmography, fixtureUrl, follow, hydrated, movieDetails, movieRow, movies, posters, prepare } from '../support/timeline.ts';

test.use({ bypassCSP: true });

const details = (page: Page) => page.getByTestId('movie-details');
const strip = (page: Page) => page.getByTestId('movie-details-strip');
const action = (page: Page, name: string) => details(page).getByRole('button', { name, exact: true });

/** Opens a row's details and waits for the modal to take Escape: react-native-web makes it active once its fade-in ends. */
async function open(page: Page, row: Locator) {
  await row.click();
  await expect(details(page)).toBeVisible();
  await expect(page.locator('[role="dialog"][aria-modal="true"]')).toHaveCount(2);
}

/** One person following films; returns the timeline items (application ids) by film index. */
async function followFilms(page: Page, person: number, base: number) {
  const films = movies(base, 3, 0);
  await prepare(page, { [person]: filmography(person, films) });
  await follow(page, person);
  const items = await hydrated(page, 1, 3, false);
  await enter(page);
  return films.map(film => items.find(item => item.title === film.title)!);
}

test('a timeline movie opens its details, toggles the watchlist and dismisses', async ({ page }) => {
  const person = 4401001;
  await posters(page);
  const [first] = await followFilms(page, person, 44000);
  const row = movieRow(page, first.id).getByRole('button', { name: first.title, exact: true });

  // Rows keep the default cursor, not a pointing hand.
  expect(await row.evaluate(element => getComputedStyle(element).cursor)).toBe('auto');

  // 1. It lands on CAST with the followed person first. With no TMDB movie details
  // fixture the fixture server answers 404, so the stored credits are served.
  await open(page, row);
  await expect(details(page).getByRole('tab', { name: 'CAST' })).toHaveAttribute('aria-selected', 'true');
  await expect(details(page).getByRole('tab', { name: 'FOLLOWING' })).toHaveCount(0);
  const cast = details(page).getByTestId('movie-details-panel-cast');
  await expect(cast.getByTestId(/^credit-row-cast-/).first()).toContainText('Fixture person ' + person);
  await expect(cast.getByText('Visitor', { exact: true })).toBeVisible();
  // The list shows 3.6 people (8 px padding above and below) before it scrolls.
  const panel = (await cast.boundingBox())!;
  const credit = (await cast.getByTestId(/^credit-row-/).first().boundingBox())!;
  expect((panel.height - 16) / credit.height).toBeCloseTo(3.6, 1);
  // The card is min(420, window width - 48) wide.
  expect((await details(page).boundingBox())!.width).toBe(Math.min(420, page.viewportSize()!.width - 48));

  // 2. CREW, in server order (credits are written in provider credit id order: Director before Writer).
  await details(page).getByRole('tab', { name: 'CREW' }).click();
  const crew = details(page).getByTestId('movie-details-panel-crew');
  await expect(crew.getByText('Director · Writer', { exact: true })).toBeVisible();
  await expect(crew.getByText('Fixture person ' + person, { exact: true })).toHaveCount(1);

  // 3. Add saves by application id and keeps the modal open; keyboard focus stays on the relabelled button.
  await action(page, 'Add +').focus();
  await page.keyboard.press('Enter');
  await expect(action(page, 'Added ✓')).toBeFocused();
  await expect(details(page)).toBeVisible();
  await expect.poll(async () => {
    const profile = await (await page.request.get('/api/v1/profile')).json() as { watchlist: { movies: { id: number }[] } };
    return profile.watchlist.movies.map(movie => movie.id);
  }).toEqual([first.id]);

  // 4. Seen toggles in place.
  await action(page, 'Seen?').focus();
  await page.keyboard.press('Enter');
  await expect(action(page, 'Seen ✓')).toBeFocused();
  await expect(details(page)).toBeVisible();

  // 5. Escape dismisses and returns focus to the row; so does a click outside the card.
  await page.keyboard.press('Escape');
  await expect(details(page)).toHaveCount(0);
  await expect(row).toBeFocused();
  await open(page, row);
  await page.mouse.click(4, 4);
  await expect(details(page)).toHaveCount(0);
});

function crc32(bytes: Uint8Array): number {
  let crc = ~0;
  for (const byte of bytes) {
    crc ^= byte;
    for (let k = 0; k < 8; k++) crc = (crc >>> 1) ^ (0xedb88320 & -(crc & 1));
  }
  return ~crc >>> 0;
}
function chunk(type: string, data: Uint8Array): Buffer {
  const body = Buffer.concat([Buffer.from(type, 'latin1'), data]);
  const length = Buffer.alloc(4); length.writeUInt32BE(data.length);
  const crc = Buffer.alloc(4); crc.writeUInt32BE(crc32(body));
  return Buffer.concat([length, body, crc]);
}
/** A 100x160 RGB PNG of five vertical colour stripes. */
function stripes(): Buffer {
  const colors = [[200, 30, 30], [30, 160, 40], [30, 60, 200], [230, 200, 40], [120, 40, 160]];
  const width = 100, height = 160;
  const rows = Buffer.alloc((width * 3 + 1) * height);
  for (let y = 0; y < height; y++) {
    const start = y * (width * 3 + 1);
    for (let x = 0; x < width; x++) rows.set(colors[Math.floor(x / 20)], start + 1 + x * 3);
  }
  const header = Buffer.alloc(13);
  header.writeUInt32BE(width, 0); header.writeUInt32BE(height, 4); header[8] = 8; header[9] = 2;
  return Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk('IHDR', header), chunk('IDAT', deflateSync(rows)), chunk('IEND', new Uint8Array())]);
}

test('the strip is a gradient of the loaded poster', async ({ page }) => {
  const requested: string[] = [];
  const png = stripes();
  await page.route('https://image.tmdb.org/**', async route => {
    requested.push(route.request().url());
    await route.fulfill({ headers: { 'Access-Control-Allow-Origin': '*' }, contentType: 'image/png', body: png });
  });
  const [withoutPoster, withPoster] = await followFilms(page, 4402001, 45000);
  const posterUrl = (url: string) => url.includes('/timeline-45001.png');
  const poster = movieRow(page, withPoster.id).locator('img');
  await expect.poll(() => poster.evaluate(image => (image as HTMLImageElement).complete && (image as HTMLImageElement).naturalWidth)).toBe(100);

  await open(page, movieRow(page, withPoster.id).getByRole('button'));
  const gradient = await strip(page).evaluate(node => getComputedStyle(node).backgroundImage);
  expect(gradient.startsWith('linear-gradient(90deg')).toBe(true);
  // extract-colors decides how many colours a poster has.
  expect(gradient.match(/rgb\(/g)?.length).toBeGreaterThanOrEqual(2);
  // Its lower edge fades into the modal.
  expect(await strip(page).evaluate(node => getComputedStyle(node).maskImage)).toContain('linear-gradient');
  expect(requested.filter(posterUrl)).toHaveLength(1);
  await page.keyboard.press('Escape');
  await expect(details(page)).toHaveCount(0);

  await open(page, movieRow(page, withoutPoster.id).getByRole('button'));
  expect(await strip(page).evaluate(node => getComputedStyle(node).backgroundImage)).toBe('none');
  expect(await strip(page).evaluate(node => getComputedStyle(node).backgroundColor)).not.toBe('rgba(0, 0, 0, 0)');
  expect(requested.filter(posterUrl)).toHaveLength(1);
});

interface Credit { id: number | null; provider: string; provider_id: number; name: string; credit_type: string; credit_order: number | null; credit_job: string | null }
const withoutIds = (credits: Credit[]) => credits.map(({ id: _id, ...rest }) => rest);
const fixtureCounts = async (page: Page) =>
  (await (await page.request.get(fixtureUrl + '/__counts')).json()) as { movieDetailsTotal: number; byMovie: Record<string, number> };
const detailsResponse = (page: Page, id: number) => page.waitForResponse(response => new URL(response.url()).pathname === '/api/v1/movies/' + id);

test('a stale movie is served from TMDB, merged with stored credits, then from the database', async ({ page }) => {
  const person = 4403001;
  const photos: string[] = [];
  await page.route('https://image.tmdb.org/**', async route => {
    photos.push(new URL(route.request().url()).pathname);
    await route.fulfill({ headers: { 'Access-Control-Allow-Origin': '*' }, contentType: 'image/svg+xml', body: '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>' });
  });
  const films = movies(46000, 3, 0);
  // Films 1 and 2 credit the followed person as cast only.
  const [, film, failing] = films;
  const billed = Array.from({ length: 14 }, (_, order) => ({ id: 4403100 + order, name: 'Billed ' + order, credit_id: 'e2e-cast-' + String(order).padStart(2, '0'), character: 'Role ' + order, order, profile_path: null }));
  // Outside the top 14, so only the stored credit shows the followed person.
  const followed = { id: person, name: 'Fixture person ' + person, credit_id: person + '-cast-' + film.id, character: 'Visitor', order: 20, profile_path: null };
  const crewPeople = [
    { id: 4403201, name: 'Crew director', credit_id: 'e2e-crew-b', department: 'Directing', job: 'Director', profile_path: '/e2e-crew-director.png' },
    { id: 4403202, name: 'Crew writer', credit_id: 'e2e-crew-a', department: 'Writing', job: 'Writer', profile_path: '/e2e-crew-writer.png' },
  ];
  await prepare(page, { [person]: filmography(person, films) }, {
    movieDetails: { [film.id]: { ...movieDetails(film, [followed, ...billed], crewPeople), delayMs: 1500 }, [failing.id]: { status: 500 } },
  });
  await follow(page, person);
  const items = await hydrated(page, 1, 3, false);
  await enter(page);
  const stale = items.find(item => item.title === film.title)!;
  const unavailable = items.find(item => item.title === failing.title)!;
  const castRows = details(page).getByTestId('movie-details-panel-cast').getByTestId(/^credit-row-cast-/);

  // First open: the pulse covers the TMDB fetch; CAST shows the followed person first, then TMDB's cast in billing order.
  const served = detailsResponse(page, stale.id);
  await open(page, movieRow(page, stale.id).getByRole('button', { name: stale.title, exact: true }));
  await expect(details(page).getByRole('progressbar', { name: 'Loading people' })).toBeVisible();
  const first = await served;
  expect(first.headers()['cache-control']).toBe('private, max-age=300');
  const firstCredits = ((await first.json()) as { credits: Credit[] }).credits;
  await expect(castRows).toHaveCount(15);
  await expect(castRows.first()).toContainText('Fixture person ' + person);
  for (const order of [0, 1, 13]) await expect(castRows.nth(1 + order)).toContainText('Billed ' + order);
  await expect(details(page).getByRole('progressbar')).toHaveCount(0);
  // CREW is drawn before it is opened: its photos are already requested.
  await expect.poll(() => photos.filter(path => path.includes('/e2e-crew-')).length).toBe(2);
  expect((await fixtureCounts(page)).byMovie[film.id]).toBe(1);
  // People new to the database have no application id yet; the followed person does.
  expect(firstCredits.filter(c => c.id === null).map(c => c.provider_id).sort()).toEqual([...billed, ...crewPeople].map(p => p.id).sort());
  expect(firstCredits.find(c => c.provider_id === person)!.id).toEqual(expect.any(Number));

  // Once the background write lands, reads come from the database (TMDB is not called again), in the same order.
  let last!: Awaited<ReturnType<Page['request']['get']>>;
  let previous = 1, unchanged = 0;
  await expect.poll(async () => {
    last = await page.request.get('/api/v1/movies/' + stale.id + '?include=credits');
    const calls = (await fixtureCounts(page)).byMovie[film.id];
    unchanged = calls === previous ? unchanged + 1 : 0;
    previous = calls;
    return unchanged;
  }, { timeout: 20000 }).toBeGreaterThanOrEqual(2);
  expect(last.headers()['cache-control']).toBe('private, max-age=300');
  const stored = ((await last.json()) as { credits: Credit[] }).credits;
  expect(withoutIds(stored)).toEqual(withoutIds(firstCredits));
  expect(stored.every(c => typeof c.id === 'number')).toBe(true);
  await page.keyboard.press('Escape');
  await expect(details(page)).toHaveCount(0);

  // TMDB failing: the stored credits are served, and not kept in the browser cache.
  const fallback = detailsResponse(page, unavailable.id);
  await open(page, movieRow(page, unavailable.id).getByRole('button', { name: unavailable.title, exact: true }));
  expect((await fallback).headers()['cache-control']).toBe('no-store');
  await expect(castRows).toHaveCount(1);
  await expect(castRows.first()).toContainText('Fixture person ' + person);
  expect((await fixtureCounts(page)).byMovie[failing.id]).toBe(1);
});

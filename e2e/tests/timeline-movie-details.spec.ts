import { deflateSync } from 'node:zlib';
import { expect, test, type Locator, type Page } from '@playwright/test';

import { enter, filmography, follow, hydrated, movieRow, movies, posters, prepare } from '../support/timeline.ts';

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

  // 1. FOLLOWING: the followed person with their cast role before their crew jobs,
  // crew in server order (credits are written in provider credit id order: Director before Writer).
  await open(page, row);
  await expect(details(page).getByRole('tab', { name: 'FOLLOWING' })).toHaveAttribute('aria-selected', 'true');
  await expect(details(page).getByText('Fixture person ' + person, { exact: true })).toBeVisible();
  await expect(details(page).getByText('Visitor · Director · Writer', { exact: true })).toBeVisible();
  // The list shows 3.6 people (8 px padding above and below) before it scrolls.
  const panel = (await details(page).getByTestId('movie-details-panel').boundingBox())!;
  const credit = (await details(page).getByTestId(/^credit-row-/).first().boundingBox())!;
  expect((panel.height - 16) / credit.height).toBeCloseTo(3.6, 1);

  // 2. CAST and CREW.
  await details(page).getByRole('tab', { name: 'CAST' }).click();
  await expect(details(page).getByText('Visitor', { exact: true })).toBeVisible();
  await details(page).getByRole('tab', { name: 'CREW' }).click();
  await expect(details(page).getByText('Director · Writer', { exact: true })).toBeVisible();
  await expect(details(page).getByText('Fixture person ' + person, { exact: true })).toHaveCount(1);

  // 3. Add saves by application id and keeps the modal open; keyboard focus stays on the relabelled button.
  await action(page, 'Add +').focus();
  await page.keyboard.press('Enter');
  await expect(action(page, 'Added')).toBeFocused();
  await expect(details(page)).toBeVisible();
  await expect.poll(async () => {
    const profile = await (await page.request.get('/api/v1/profile')).json() as { watchlist: { movies: { id: number }[] } };
    return profile.watchlist.movies.map(movie => movie.id);
  }).toEqual([first.id]);

  // 4. Seen toggles in place.
  await action(page, 'Seen?').focus();
  await page.keyboard.press('Enter');
  await expect(action(page, 'Seen ✔')).toBeFocused();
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

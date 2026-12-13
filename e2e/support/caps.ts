import { expect, request as playwrightRequest, type APIRequestContext, type Page } from '@playwright/test';
import { fixtureUrl } from './timeline.ts';

// The backend keeps the first seven results of a provider search.
const PER_SEARCH = 7;
// Each guest session may reach the provider ten times; leave headroom.
const SEARCHES_PER_SESSION = 8;
const FIRST_MOVIE = 910001, FIRST_PERSON = 920001;

const syntheticMovie = (id: number) => ({ id, title: 'Cap Film ' + id, release_date: '2001-01-01', overview: null, poster_path: null });
const syntheticPerson = (id: number) => ({ id, name: 'Cap Person ' + id, known_for_department: 'Acting', profile_path: null, known_for: [] });

function batches(first: number, count: number) {
  const ids = Array.from({ length: count }, (_, i) => first + i);
  return Array.from({ length: Math.ceil(count / PER_SEARCH) }, (_, i) => ids.slice(i * PER_SEARCH, (i + 1) * PER_SEARCH));
}

/**
 * Catalogues synthetic results by searching for them. The catalogue is shared, so the searches run
 * in fresh guest sessions and leave the page's own provider budget alone.
 */
async function catalogue(path: string, queries: string[]) {
  for (let start = 0; start < queries.length; start += SEARCHES_PER_SESSION) {
    const session = await playwrightRequest.newContext({ baseURL: 'http://127.0.0.1:18080' });
    try {
      expect((await session.post('/api/v1/guest-session')).status()).toBe(200);
      for (const query of queries.slice(start, start + SEARCHES_PER_SESSION)) {
        expect((await session.get(path + '?query=' + encodeURIComponent(query))).status()).toBe(200);
      }
    } finally { await session.dispose(); }
  }
}

/** Saves each id through the page's session, retrying while the background catalogue write lands, as `persisted` does. */
async function saveAll(page: Page, path: string, ids: number[], body: (id: number) => object) {
  for (const id of ids) {
    await expect.poll(async () => (await page.request.post(path, { data: body(id) })).status(), { timeout: 10000 }).toBe(200);
  }
  return ids;
}

/**
 * Fills the page's watchlist with `count` synthetic movies (ids from 910001), unseen.
 * Replaces the fixture server's control, as `controlMovies` does.
 */
export async function fillWatchlist(page: Page, request: APIRequestContext, count: number): Promise<number[]> {
  const groups = batches(FIRST_MOVIE, count);
  const movieScenarios = Object.fromEntries(groups.map((ids, i) => ['Cap films ' + (i + 1), { results: ids.map(syntheticMovie) }]));
  await request.post(fixtureUrl + '/__control', { data: { movieScenarios } });
  await catalogue('/api/v1/movies/search', Object.keys(movieScenarios));
  return saveAll(page, '/api/v1/watchlist', groups.flat(), id => ({ provider: 'tmdb', provider_id: id, seen: false }));
}

/**
 * Follows `count` synthetic people (ids from 920001) in the page's session.
 * Replaces the fixture server's control, which also resets its counts.
 */
export async function fillFollowing(page: Page, request: APIRequestContext, count: number): Promise<number[]> {
  const groups = batches(FIRST_PERSON, count);
  const scenarios = Object.fromEntries(groups.map((ids, i) => ['Cap people ' + (i + 1), { results: ids.map(syntheticPerson) }]));
  await request.post(fixtureUrl + '/__control', { data: { scenarios } });
  await catalogue('/api/v1/people/search', Object.keys(scenarios));
  return saveAll(page, '/api/v1/following', groups.flat(), id => ({ provider: 'tmdb', provider_id: id }));
}

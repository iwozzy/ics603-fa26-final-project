import { WatchlistFailed } from '../../../domain/errors';
import { FakeSessions } from '../../../test-utils/fakes/following';
import { HttpWatchlistRepository } from './watchlist-repository';
import { mapWatchlistSnapshot } from './watchlist-mappers';

const movie = { provider: 'tmdb', provider_id: 5, title: 'About Time', release_date: null, poster_image_url: null, overview: null, seen: true };
const payload = { movies: [movie], limit: 10 };
const signal = () => new AbortController().signal;
const response = (body: unknown = payload, ok = true) => ({ ok, status: ok ? 200 : 500, json: async () => body }) as Response;

test('watchlist POST sends exactly provider, provider_id and seen and maps the response', async () => {
  const fetcher = jest.fn(async (_url: RequestInfo | URL, _init?: RequestInit) => response());
  const snapshot = await new HttpWatchlistRepository(fetcher, new FakeSessions()).save({ provider: 'tmdb', providerId: 5 }, true, signal());
  expect(snapshot).toEqual({ limit: 10, movies: [{ provider: 'tmdb', providerId: 5, title: 'About Time', releaseDate: null, posterImageUrl: null, overview: null, seen: true }] });
  const [url, init] = fetcher.mock.calls[0];
  expect(url).toBe('/api/v1/watchlist');
  expect(init).toMatchObject({ method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' } });
  expect(init!.body).toBe('{"provider":"tmdb","provider_id":5,"seen":true}');
});

test.each(['500', 'bad_json', 'bad_schema'])('watchlist failure %s throws WatchlistFailed without retry or readiness invalidation', async kind => {
  const fetcher = jest.fn(async () => kind === 'bad_json'
    ? ({ ok: true, status: 200, json: async () => { throw new Error('JSON'); } }) as unknown as Response
    : response(kind === 'bad_schema' ? { movies: [] } : payload, kind !== '500'));
  const sessions = new FakeSessions();
  const invalidate = jest.spyOn(sessions, 'invalidate');
  await expect(new HttpWatchlistRepository(fetcher, sessions).save({ provider: 'tmdb', providerId: 5 }, false, signal())).rejects.toBeInstanceOf(WatchlistFailed);
  expect(fetcher).toHaveBeenCalledTimes(1);
  expect(invalidate).not.toHaveBeenCalled();
});

test.each([0, -1, 1.5, Number.MAX_SAFE_INTEGER + 1])('rejects invalid identity %s before dispatch', async id => {
  const fetcher = jest.fn();
  await expect(new HttpWatchlistRepository(fetcher, new FakeSessions()).save({ provider: 'tmdb', providerId: id }, false, signal())).rejects.toBeInstanceOf(WatchlistFailed);
  expect(fetcher).not.toHaveBeenCalled();
});

test('rejects non-boolean seen before dispatch', async () => {
  const fetcher = jest.fn();
  await expect(new HttpWatchlistRepository(fetcher, new FakeSessions()).save({ provider: 'tmdb', providerId: 5 }, 1 as unknown as boolean, signal())).rejects.toBeInstanceOf(WatchlistFailed);
  expect(fetcher).not.toHaveBeenCalled();
});

test('watchlist mapper rejects more than ten movies', () => {
  expect(() => mapWatchlistSnapshot({ movies: Array.from({ length: 11 }, (_, i) => ({ ...movie, provider_id: i + 1 })), limit: 10 })).toThrow();
});

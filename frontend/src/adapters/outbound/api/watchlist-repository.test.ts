import { WatchlistFailed } from '../../../domain/errors';
import { FakeSessions } from '../../../test-utils/fakes/following';
import { HttpWatchlistRepository } from './watchlist-repository';
import { mapWatchlistSnapshot } from './watchlist-mappers';

const movie = { id: 1, provider: 'tmdb', provider_id: 5, title: 'About Time', release_date: null, poster_image_url: null, overview: null, seen: true };
const payload = { movies: [movie], limit: 100 };
const signal = () => new AbortController().signal;
const response = (body: unknown = payload, ok = true) => ({ ok, status: ok ? 200 : 500, json: async () => body }) as Response;

test('watchlist POST sends exactly provider, provider_id and seen and maps the response', async () => {
  const fetcher = jest.fn(async (_url: RequestInfo | URL, _init?: RequestInit) => response());
  const snapshot = await new HttpWatchlistRepository(fetcher, new FakeSessions()).save({ provider: 'tmdb', providerId: 5 }, true, signal());
  expect(snapshot).toEqual({ limit: 100, movies: [{ id: 1, provider: 'tmdb', providerId: 5, title: 'About Time', releaseDate: null, posterImageUrl: null, overview: null, seen: true }] });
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
  expect(() => mapWatchlistSnapshot({ movies: Array.from({ length: 101 }, (_, i) => ({ ...movie, provider_id: i + 1 })), limit: 100 })).toThrow();
});

const empty = (status: number) => ({ ok: status >= 200 && status < 300, status, json: async () => { throw new Error('no body'); } }) as unknown as Response;

test('remove sends DELETE with identity body and accepts only 204', async () => {
  const fetcher = jest.fn(async (_url: RequestInfo | URL, _init?: RequestInit) => empty(204));
  const repository = new HttpWatchlistRepository(fetcher, new FakeSessions());
  await expect(repository.remove({ provider: 'tmdb', providerId: 5 }, signal())).resolves.toBeUndefined();
  const [url, init] = fetcher.mock.calls[0];
  expect(url).toBe('/api/v1/watchlist');
  expect(init).toMatchObject({ method: 'DELETE', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' } });
  expect(init!.body).toBe('{"provider":"tmdb","provider_id":5}');
  for (const status of [200, 500]) {
    const failing = jest.fn(async () => empty(status));
    await expect(new HttpWatchlistRepository(failing, new FakeSessions()).remove({ provider: 'tmdb', providerId: 5 }, signal())).rejects.toBeInstanceOf(WatchlistFailed);
    expect(failing).toHaveBeenCalledTimes(1);
  }
});

test('setSeen sends PATCH with seen and accepts only 204', async () => {
  const fetcher = jest.fn(async (_url: RequestInfo | URL, _init?: RequestInit) => empty(204));
  const repository = new HttpWatchlistRepository(fetcher, new FakeSessions());
  await expect(repository.setSeen({ provider: 'tmdb', providerId: 5 }, false, signal())).resolves.toBeUndefined();
  const [url, init] = fetcher.mock.calls[0];
  expect(url).toBe('/api/v1/watchlist');
  expect(init).toMatchObject({ method: 'PATCH', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' } });
  expect(init!.body).toBe('{"provider":"tmdb","provider_id":5,"seen":false}');
  for (const status of [200, 500]) {
    const failing = jest.fn(async () => empty(status));
    await expect(new HttpWatchlistRepository(failing, new FakeSessions()).setSeen({ provider: 'tmdb', providerId: 5 }, true, signal())).rejects.toBeInstanceOf(WatchlistFailed);
  }
});

test('remove and setSeen reject invalid input before dispatch', async () => {
  const fetcher = jest.fn();
  const repository = new HttpWatchlistRepository(fetcher, new FakeSessions());
  await expect(repository.remove({ provider: 'tmdb', providerId: 0 }, signal())).rejects.toBeInstanceOf(WatchlistFailed);
  await expect(repository.setSeen({ provider: 'tmdb', providerId: 5 }, 1 as unknown as boolean, signal())).rejects.toBeInstanceOf(WatchlistFailed);
  expect(fetcher).not.toHaveBeenCalled();
});

test.each(['remove', 'setSeen'] as const)('%s ensures the session first and honors abort', async method => {
  const order: string[] = [];
  const sessions = new FakeSessions();
  sessions.ensureImpl = async () => { order.push('ensure'); };
  const fetcher = jest.fn(async () => { order.push('fetch'); return empty(204); });
  const call = (repository: HttpWatchlistRepository, abortSignal: AbortSignal) => method === 'remove'
    ? repository.remove({ provider: 'tmdb', providerId: 5 }, abortSignal)
    : repository.setSeen({ provider: 'tmdb', providerId: 5 }, true, abortSignal);
  await call(new HttpWatchlistRepository(fetcher, sessions), signal());
  expect(order).toEqual(['ensure', 'fetch']);

  let release: () => void = () => {};
  const gated = new FakeSessions();
  gated.ensureImpl = () => new Promise(resolve => { release = resolve; });
  const blocked = jest.fn(async () => empty(204));
  const controller = new AbortController();
  const request = call(new HttpWatchlistRepository(blocked, gated), controller.signal);
  controller.abort(); release();
  await expect(request).rejects.toBeInstanceOf(WatchlistFailed);
  expect(blocked).not.toHaveBeenCalled();

  const failing = new FakeSessions();
  failing.ensureImpl = async () => { throw new Error('bootstrap'); };
  const never = jest.fn(async () => empty(204));
  await expect(call(new HttpWatchlistRepository(never, failing), signal())).rejects.toBeInstanceOf(WatchlistFailed);
  expect(never).not.toHaveBeenCalled();
});

test('sends {id, seen} for a stored movie on POST, PATCH and {id} on DELETE', async () => {
  const fetcher = jest.fn(async (_url: RequestInfo | URL, init?: RequestInit) => init?.method === 'POST' ? response() : empty(204));
  const repository = new HttpWatchlistRepository(fetcher, new FakeSessions());
  await repository.save({ id: 550 }, true, signal());
  await repository.setSeen({ id: 550 }, false, signal());
  await repository.remove({ id: 550 }, signal());
  expect(fetcher.mock.calls.map(([, init]) => [init!.method, init!.body])).toEqual([
    ['POST', '{"id":550,"seen":true}'],
    ['PATCH', '{"id":550,"seen":false}'],
    ['DELETE', '{"id":550}'],
  ]);
});

test('keeps the TMDB body for a TMDB target, even one that also has an id', async () => {
  const fetcher = jest.fn(async (_url: RequestInfo | URL, _init?: RequestInit) => empty(204));
  const repository = new HttpWatchlistRepository(fetcher, new FakeSessions());
  const entry = { id: 550, provider: 'tmdb' as const, providerId: 5, title: 'About Time', releaseDate: null, posterImageUrl: null, overview: null, seen: true };
  await repository.remove(entry, signal());
  await repository.setSeen(entry, false, signal());
  expect(fetcher.mock.calls.map(([, init]) => init!.body)).toEqual(['{"provider":"tmdb","provider_id":5}', '{"provider":"tmdb","provider_id":5,"seen":false}']);
});

test.each([0, -1, 1.5, Number.MAX_SAFE_INTEGER + 1])('rejects invalid stored movie id %s before dispatch', async id => {
  const fetcher = jest.fn();
  const repository = new HttpWatchlistRepository(fetcher, new FakeSessions());
  await expect(repository.save({ id }, false, signal())).rejects.toBeInstanceOf(WatchlistFailed);
  await expect(repository.remove({ id }, signal())).rejects.toBeInstanceOf(WatchlistFailed);
  await expect(repository.setSeen({ id }, true, signal())).rejects.toBeInstanceOf(WatchlistFailed);
  expect(fetcher).not.toHaveBeenCalled();
});

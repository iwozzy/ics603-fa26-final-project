import { ProfileFailed } from '../../../domain/errors';
import { FakeSessions } from '../../../test-utils/fakes/following';
import { HttpGuestSessionRepository } from './guest-session-repository';
import { HttpProfileRepository } from './profile-repository';
import { mapProfileSnapshot } from './watchlist-mappers';

const person = { id: 17, provider: 'tmdb', provider_id: 4139, name: 'Tom', known_for_department: null, profile_image_url: null, known_for: ['Alien'] };
const movie = { id: 550, provider: 'tmdb', provider_id: 122906, title: 'About Time', release_date: '2013-11-08', poster_image_url: 'https://image.tmdb.org/t/p/w92/a.jpg', overview: 'Time travel.', seen: true };
const payload = { following: { people: [person], limit: 50 }, watchlist: { movies: [movie], limit: 100 } };
const signal = () => new AbortController().signal;
const response = (body: unknown = payload, ok = true) => ({ ok, status: ok ? 200 : 500, json: async () => body }) as Response;

test('profile GET reads both lists from /api/v1/profile without caching', async () => {
  const fetcher = jest.fn(async (_url: RequestInfo | URL, _init?: RequestInit) => response());
  const sessions = new FakeSessions();
  const profile = await new HttpProfileRepository(fetcher, sessions).get(signal());
  expect(profile).toEqual({
    following: { limit: 50, people: [{ id: 17, provider: 'tmdb', providerId: 4139, name: 'Tom', knownForDepartment: null, profileImageUrl: null, knownFor: ['Alien'] }] },
    watchlist: { limit: 100, movies: [{ id: 550, provider: 'tmdb', providerId: 122906, title: 'About Time', releaseDate: '2013-11-08', posterImageUrl: 'https://image.tmdb.org/t/p/w92/a.jpg', overview: 'Time travel.', seen: true }] },
  });
  expect(fetcher).toHaveBeenCalledTimes(1);
  const [url, init] = fetcher.mock.calls[0];
  expect(url).toBe('/api/v1/profile');
  expect(init).toMatchObject({ method: 'GET', cache: 'no-store', credentials: 'same-origin' });
});

test.each(['500', 'bad_json', 'bad_schema'])('profile failure %s throws ProfileFailed and invalidates readiness', async kind => {
  const fetcher = jest.fn(async () => kind === 'bad_json'
    ? ({ ok: true, status: 200, json: async () => { throw new Error('JSON'); } }) as unknown as Response
    : response(kind === 'bad_schema' ? { following: payload.following } : payload, kind !== '500'));
  const sessions = new FakeSessions();
  const invalidate = jest.spyOn(sessions, 'invalidate');
  await expect(new HttpProfileRepository(fetcher, sessions).get(signal())).rejects.toBeInstanceOf(ProfileFailed);
  expect(invalidate).toHaveBeenCalledTimes(1);
  expect(fetcher).toHaveBeenCalledTimes(1);
});

test('aborted profile read does not invalidate readiness', async () => {
  let finish!: (r: Response) => void;
  const fetcher = jest.fn(() => new Promise<Response>(resolve => { finish = resolve; }));
  const sessions = new FakeSessions();
  const invalidate = jest.spyOn(sessions, 'invalidate');
  const controller = new AbortController();
  const request = new HttpProfileRepository(fetcher, sessions).get(controller.signal);
  await Promise.resolve();
  controller.abort();
  finish?.(response());
  await expect(request).rejects.toBeInstanceOf(ProfileFailed);
  expect(invalidate).not.toHaveBeenCalled();
});

test('maps application ids for followed people and watchlist movies', async () => {
  const fetcher = jest.fn(async (_url: RequestInfo | URL, _init?: RequestInit) => response());
  const profile = await new HttpProfileRepository(fetcher, new FakeSessions()).get(signal());
  expect(profile.following.people[0].id).toBe(17);
  expect(profile.watchlist.movies[0].id).toBe(550);
});

test('profile mapper validates limits and identities', () => {
  expect(() => mapProfileSnapshot({ ...payload, watchlist: { movies: [], limit: 99 } })).toThrow();
  expect(() => mapProfileSnapshot({ ...payload, watchlist: { movies: [{ ...movie, provider_id: 0 }], limit: 100 } })).toThrow();
  expect(() => mapProfileSnapshot({ ...payload, watchlist: { movies: [{ ...movie, seen: 'yes' }], limit: 100 } })).toThrow();
  expect(mapProfileSnapshot({ following: { people: [], limit: 50 }, watchlist: { movies: [], limit: 100 } }))
    .toEqual({ following: { people: [], limit: 50 }, watchlist: { movies: [], limit: 100 } });
});

test('failed ordinary profile read marks readiness stale so the next read can discover a new guest', async () => {
  let bootstraps = 0, gets = 0;
  const empty = { following: { people: [], limit: 50 }, watchlist: { movies: [], limit: 100 } };
  const fetcher = jest.fn(async (url: RequestInfo | URL, _init?: RequestInit) => {
    if (url === '/api/v1/guest-session') {
      bootstraps++;
      return { ok: true, status: 200, headers: new Headers({ 'X-Lumiere-Guest-Created': bootstraps > 1 ? 'true' : 'false' }), json: async () => ({}) } as Response;
    }
    gets++;
    return gets === 2 ? response({}, false) : response(gets > 2 ? empty : payload);
  });
  const sessions = new HttpGuestSessionRepository(fetcher);
  const created = jest.fn(); sessions.subscribeIdentityCreated(created);
  const repository = new HttpProfileRepository(fetcher, sessions);
  expect((await repository.get(signal())).following.people).toHaveLength(1);
  await expect(repository.get(signal())).rejects.toThrow();
  expect(bootstraps).toBe(1); expect(created).not.toHaveBeenCalled();
  expect(await repository.get(signal())).toEqual(empty);
  expect(bootstraps).toBe(2); expect(created.mock.calls).toEqual([[1]]);
  expect(gets).toBe(3);
});

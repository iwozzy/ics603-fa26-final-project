import { HttpPeopleSearchRepository } from './people-search-repository';
import { mapMovieSearchResult } from './movie-search-mappers';
import { HttpGuestSessionRepository } from './guest-session-repository';
import { HttpMovieSearchRepository } from './movie-search-repository';
import { SearchFailed } from '../../../domain/errors';
import { MAX_PHOTO_BYTES } from '../../../domain/movie-photo';

const payload = { query: 'Tom', movies: [{ provider: 'tmdb', provider_id: 4139, title: 'Tom', release_date: null, poster_image_url: null, overview: 'Full overview', id: 42 }] };
function response(status: number, body: unknown = payload): Response {
  return { ok: status === 200, status, headers: new Headers({ 'X-Lumiere-Guest-Created': 'false' }), json: async () => body } as Response;
}
function harness(searchResponse = response(200)) {
  const fetcher = jest.fn<ReturnType<typeof fetch>, [input: RequestInfo | URL, init?: RequestInit]>().mockImplementation(async (url) => url === '/api/v1/guest-session' ? response(200) : searchResponse);
  const sessions = new HttpGuestSessionRepository(fetcher);
  return { fetcher, sessions, repository: new HttpMovieSearchRepository(fetcher, sessions) };
}
const signal = () => new AbortController().signal;

test('encodes once, uses cookie transport and platform cache, strips ids', async () => {
  const { repository, fetcher } = harness();
  const result = await repository.search("Timothée O'Neil & 李😀", signal());
  const [url, options] = fetcher.mock.calls[1];
  expect(url).toBe('/api/v1/movies/search?query=' + encodeURIComponent("Timothée O'Neil & 李😀"));
  expect(options?.credentials).toBe('same-origin');
  expect(options?.cache).toBeUndefined();
  expect(options?.headers).toBeUndefined();
  expect(result.movies[0]).toEqual({ provider: 'tmdb', providerId: 4139, title: 'Tom', releaseDate: null, posterImageUrl: null, overview: 'Full overview' });
  expect(result.movies[0]).not.toHaveProperty('id');
});

test('test_repeated_calls_use_transport_without_result_cache', async () => {
  const { repository, fetcher } = harness();
  await repository.search('Tom', signal());
  await repository.search('Tom', signal());
  expect(fetcher.mock.calls.filter(([url]) => String(url).startsWith('/api/v1/movies/search'))).toHaveLength(2);
  expect(fetcher.mock.calls.filter(([url]) => url === '/api/v1/guest-session')).toHaveLength(1);
});

test.each(['500', 'bad_json', 'bad_schema', 'abort'])('test_500_bad_json_bad_schema_abort_reject_without_retry %s', async kind => {
  const bad = kind === '500' ? response(500) : kind === 'bad_schema' ? response(200, { query: 'Tom', movies: null }) : response(200);
  if (kind === 'bad_json') bad.json = async () => { throw new Error('bad JSON'); };
  const { repository, fetcher } = harness(bad);
  const controller = new AbortController();
  if (kind === 'abort') controller.abort();
  await expect(repository.search('Tom', controller.signal)).rejects.toThrow();
  const calls = fetcher.mock.calls.filter(([url]) => String(url).startsWith('/api/v1/movies/search'));
  expect(calls).toHaveLength(kind === 'abort' ? 0 : 1);
  if (kind !== 'abort') {
    await expect(repository.search('Tom', signal())).rejects.toThrow();
    expect(fetcher.mock.calls.filter(([url]) => url === '/api/v1/guest-session')).toHaveLength(2);
  }
});

test('test_bootstrap_is_coalesced_and_reused', async () => {
  const { sessions, fetcher } = harness();
  await Promise.all([sessions.ensure(signal()), sessions.ensure(signal())]);
  await sessions.ensure(signal());
  expect(fetcher).toHaveBeenCalledTimes(1);
  sessions.invalidate();
  await sessions.ensure(signal());
  expect(fetcher).toHaveBeenCalledTimes(2);
});

test('bootstrap failure never dispatches search', async () => {
  const fetcher = jest.fn(async () => response(500));
  const repository = new HttpMovieSearchRepository(fetcher, new HttpGuestSessionRepository(fetcher));
  await expect(repository.search('Tom', signal())).rejects.toThrow();
  expect(fetcher.mock.calls).toHaveLength(1);
});

test('cancelling one bootstrap waiter leaves another submission usable', async () => {
  let finish!: (response: Response) => void;
  const fetcher = jest.fn(() => new Promise<Response>(resolve => { finish = resolve; }));
  const sessions = new HttpGuestSessionRepository(fetcher);
  const a = new AbortController();
  const first = sessions.ensure(a.signal);
  const second = sessions.ensure(signal()).then(() => true, () => false);
  a.abort();
  await expect(first).rejects.toThrow();
  finish(response(200));
  expect(await second).toBe(true);
  await sessions.ensure(signal());
  expect(fetcher).toHaveBeenCalledTimes(1);
});

test('accepts a response query containing 200 non-BMP code points', async () => {
  const { repository } = harness(response(200, { query: '😀'.repeat(200), movies: [] }));
  await expect(repository.search('😀'.repeat(200), signal())).resolves.toEqual({ query: '😀'.repeat(200), movies: [] });
});

function payloadWithId(id: number) { return { ...payload, movies: [{ ...payload.movies[0], provider_id: id }] }; }
test('retains exact safe provider identity and rejects unsafe numbers', () => {
  expect(mapMovieSearchResult(payloadWithId(Number.MAX_SAFE_INTEGER)).movies[0].providerId).toBe(Number.MAX_SAFE_INTEGER);
  for (const id of [Number.MAX_SAFE_INTEGER + 1, 0, -1, 1.5]) {
    expect(() => mapMovieSearchResult(payloadWithId(id))).toThrow();
  }
});

test('movie cancellation during shared bootstrap leaves People usable', async () => {
  let finish!: (value: Response) => void;
  const fetcher = jest.fn((url: RequestInfo | URL) => url === '/api/v1/guest-session'
    ? new Promise<Response>(resolve => { finish = resolve; })
    : Promise.resolve(response(200, { query: 'Tom', people: [] })));
  const sessions = new HttpGuestSessionRepository(fetcher);
  const controller = new AbortController();
  const movies = new HttpMovieSearchRepository(fetcher, sessions).search('Title', controller.signal);
  const people = new HttpPeopleSearchRepository(fetcher, sessions).search('Tom', signal());
  controller.abort();
  await expect(movies).rejects.toThrow();
  finish(response(200));
  await expect(people).resolves.toEqual({ query: 'Tom', people: [] });
  expect(fetcher.mock.calls.map(([url]) => url)).toEqual(['/api/v1/guest-session', '/api/v1/people/search?query=Tom']);
});

test.each(['bootstrap', 'request', 'json'])('eight second deadline includes %s', async stage => {
  jest.useFakeTimers();
  const never = () => new Promise<Response>(() => {});
  const fetcher = jest.fn((url: RequestInfo | URL) => {
    if (url === '/api/v1/guest-session') return stage === 'bootstrap' ? never() : Promise.resolve(response(200));
    if (stage === 'request') return never();
    return Promise.resolve({ ...response(200), json: () => new Promise(() => {}) } as Response);
  });
  try {
    const repository = new HttpMovieSearchRepository(fetcher, new HttpGuestSessionRepository(fetcher));
    const pending = expect(repository.search('Title', signal())).rejects.toThrow();
    await jest.advanceTimersByTimeAsync(8000);
    await pending;
    expect(fetcher.mock.calls).toHaveLength(stage === 'bootstrap' ? 1 : 2);
  } finally { jest.useRealTimers(); }
});

test.each([
  ['a'.repeat(31), 40_000],
  ['🎬'.repeat(31), 40_000],
  ['a'.repeat(30), 8000],
  ['🎬'.repeat(30), 8000],
])('note queries get a forty second deadline (%s)', async (query, deadline) => {
  jest.useFakeTimers();
  const never = () => new Promise<Response>(() => {});
  const fetcher = jest.fn((url: RequestInfo | URL) => url === '/api/v1/guest-session' ? Promise.resolve(response(200)) : never());
  try {
    const repository = new HttpMovieSearchRepository(fetcher, new HttpGuestSessionRepository(fetcher));
    let settled = false;
    const pending = repository.search(query, signal()).finally(() => { settled = true; });
    const rejected = expect(pending).rejects.toThrow(SearchFailed);
    await jest.advanceTimersByTimeAsync(deadline - 1);
    expect(settled).toBe(false);
    await jest.advanceTimersByTimeAsync(1);
    await rejected;
  } finally { jest.useRealTimers(); }
});

test('maps validated note rows and ignores extracted titles', async () => {
  const note = 'a'.repeat(31);
  const { repository } = harness(response(200, { query: note, movies: [{ provider: 'tmdb', provider_id: 244786, title: 'Whiplash', release_date: '2014-10-10', poster_image_url: null, overview: null }], extracted_titles: ['Whiplash', 'Unmatched'] }));
  const result = await repository.search(note, signal());
  expect(result).toEqual({ query: note, movies: [{ provider: 'tmdb', providerId: 244786, title: 'Whiplash', releaseDate: '2014-10-10', posterImageUrl: null, overview: null }] });
});

const photoPayload = { movies: [{ provider: 'tmdb', provider_id: 244786, title: 'Whiplash', release_date: null, poster_image_url: null, overview: null }], extracted_titles: ['Whiplash'] };

test('photo search posts the image as multipart form data', async () => {
  const { repository, fetcher } = harness(response(200, photoPayload));
  const image = new Blob([new Uint8Array([0xff, 0xd8, 0xff, 0xe0])], { type: 'image/jpeg' });
  const controller = new AbortController();
  const result = await repository.searchPhoto(image, controller.signal);
  expect(fetcher.mock.calls.map(([url]) => url)).toEqual(['/api/v1/guest-session', '/api/v1/movies/search']);
  const [, options] = fetcher.mock.calls[1];
  expect(options?.method).toBe('POST');
  expect(options?.credentials).toBe('same-origin');
  expect(options?.headers).toBeUndefined();
  expect(options?.signal).toBeInstanceOf(AbortSignal);
  expect(options?.body).toBeInstanceOf(FormData);
  const form = options?.body as FormData;
  expect([...form.keys()]).toEqual(['image']);
  const sent = form.get('image') as Blob;
  expect(sent.size).toBe(4);
  expect(new Uint8Array(await sent.arrayBuffer())).toEqual(new Uint8Array([0xff, 0xd8, 0xff, 0xe0]));
  expect(result.query).toBeUndefined();
  expect(result.movies).toEqual([{ provider: 'tmdb', providerId: 244786, title: 'Whiplash', releaseDate: null, posterImageUrl: null, overview: null }]);
});

test('photo search waits up to one hundred ten seconds', async () => {
  jest.useFakeTimers();
  const fetcher = jest.fn((url: RequestInfo | URL) => url === '/api/v1/guest-session' ? Promise.resolve(response(200)) : new Promise<Response>(() => {}));
  try {
    const repository = new HttpMovieSearchRepository(fetcher, new HttpGuestSessionRepository(fetcher));
    let settled = false;
    const pending = repository.searchPhoto(new Blob([new Uint8Array([1])]), signal()).finally(() => { settled = true; });
    const rejected = expect(pending).rejects.toThrow(SearchFailed);
    await jest.advanceTimersByTimeAsync(109_999);
    expect(settled).toBe(false);
    await jest.advanceTimersByTimeAsync(1);
    await rejected;
  } finally { jest.useRealTimers(); }
});

test('photo search failure invalidates the session; abort does not', async () => {
  const { repository, fetcher } = harness(response(500));
  const image = new Blob([new Uint8Array([1])]);
  await expect(repository.searchPhoto(image, signal())).rejects.toThrow(SearchFailed);
  await expect(repository.searchPhoto(image, signal())).rejects.toThrow(SearchFailed);
  expect(fetcher.mock.calls.filter(([url]) => url === '/api/v1/guest-session')).toHaveLength(2);
  const aborted = new AbortController();
  aborted.abort();
  await expect(repository.searchPhoto(image, aborted.signal)).rejects.toThrow(SearchFailed);
  await expect(repository.searchPhoto(image, signal())).rejects.toThrow(SearchFailed);
  expect(fetcher.mock.calls.filter(([url]) => url === '/api/v1/guest-session')).toHaveLength(3);
});

test('photo search cap matches the backend', () => {
  expect(MAX_PHOTO_BYTES).toBe(15 * 1024 * 1024);
});

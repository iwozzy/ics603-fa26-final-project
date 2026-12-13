import { HttpGuestSessionRepository } from './guest-session-repository';
import { HttpMovieSuggestionRepository } from './movie-suggestion-repository';
import { SearchFailed } from '../../../domain/errors';

const movie = { provider: 'tmdb', provider_id: 1, title: 'A', release_date: null, poster_image_url: null, overview: null };
function response(status: number, body: unknown = { movies: [movie] }): Response {
  return { ok: status === 200, status, headers: new Headers({ 'X-Lumiere-Guest-Created': 'false' }), json: async () => body } as Response;
}
function harness(suggestResponse: Response | (() => Promise<Response>) = response(200)) {
  const fetcher = jest.fn<ReturnType<typeof fetch>, [input: RequestInfo | URL, init?: RequestInit]>().mockImplementation(async url => {
    if (url === '/api/v1/guest-session') return response(200);
    return typeof suggestResponse === 'function' ? suggestResponse() : suggestResponse;
  });
  const sessions = new HttpGuestSessionRepository(fetcher);
  return { fetcher, sessions, repository: new HttpMovieSuggestionRepository(fetcher, sessions) };
}
const signal = () => new AbortController().signal;
const suggestionCalls = (fetcher: jest.Mock) => fetcher.mock.calls.filter(([url]) => url === '/api/v1/movies/suggestions');

test('posts same-origin with no body', async () => {
  const { repository, fetcher } = harness();
  await repository.suggest(signal());
  const [[url, options]] = suggestionCalls(fetcher);
  expect(url).toBe('/api/v1/movies/suggestions');
  expect(options).toMatchObject({ method: 'POST', credentials: 'same-origin' });
  expect(options?.body).toBeUndefined();
});

test('maps movies', async () => {
  const { repository } = harness();
  await expect(repository.suggest(signal())).resolves.toEqual([{ provider: 'tmdb', providerId: 1, title: 'A', releaseDate: null, posterImageUrl: null, overview: null }]);
});

test('non-ok throws SearchFailed and invalidates the session', async () => {
  const { repository, fetcher } = harness(response(500));
  await expect(repository.suggest(signal())).rejects.toThrow(SearchFailed);
  await expect(repository.suggest(signal())).rejects.toThrow(SearchFailed);
  expect(fetcher.mock.calls.filter(([url]) => url === '/api/v1/guest-session')).toHaveLength(2);
});

test('an aborted caller keeps the session', async () => {
  const { repository, fetcher } = harness(() => new Promise<Response>(() => {}));
  const controller = new AbortController();
  const pending = expect(repository.suggest(controller.signal)).rejects.toThrow(SearchFailed);
  await Promise.resolve();
  controller.abort();
  await pending;
  await expect(repository.suggest(AbortSignal.abort())).rejects.toThrow(SearchFailed);
  expect(fetcher.mock.calls.filter(([url]) => url === '/api/v1/guest-session')).toHaveLength(1);
});

test('waits 40 s, not 8 s', async () => {
  jest.useFakeTimers();
  try {
    const late = harness(() => new Promise<Response>(resolve => setTimeout(() => resolve(response(200)), 39_000)));
    const succeeded = late.repository.suggest(signal());
    await jest.advanceTimersByTimeAsync(39_000);
    await expect(succeeded).resolves.toHaveLength(1);

    const never = harness(() => new Promise<Response>(() => {}));
    let settled = false;
    const pending = never.repository.suggest(signal()).finally(() => { settled = true; });
    const rejected = expect(pending).rejects.toThrow(SearchFailed);
    await jest.advanceTimersByTimeAsync(39_999);
    expect(settled).toBe(false);
    await jest.advanceTimersByTimeAsync(1);
    await rejected;
  } finally { jest.useRealTimers(); }
});

test('more than three movies fails parsing', async () => {
  const { repository } = harness(response(200, { movies: [1, 2, 3, 4].map(id => ({ ...movie, provider_id: id })) }));
  await expect(repository.suggest(signal())).rejects.toThrow(SearchFailed);
});

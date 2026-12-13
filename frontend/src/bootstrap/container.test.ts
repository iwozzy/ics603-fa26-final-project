import { createContainer } from './container';
test('People and Movies share one bootstrap', async () => {
  let finish!: (response: Response) => void;
  const fetcher = jest.fn((url: RequestInfo | URL) => url === '/api/v1/guest-session'
    ? new Promise<Response>(resolve => { finish = resolve; })
    : Promise.resolve({ ok: true, json: async () => String(url).includes('/movies/') ? { query: 'Title', movies: [] } : { query: 'Tom', people: [] } } as Response));
  const container = createContainer(fetcher);
  const signal = new AbortController().signal;
  const people = container.searchPeople.execute('Tom', signal);
  const movies = container.searchMovies.execute('Title', signal);
  expect(fetcher).toHaveBeenCalledTimes(1);
  finish({ ok: true, headers: new Headers({ 'X-Lumiere-Guest-Created': 'false' }) } as Response);
  await expect(people).resolves.toEqual({ query: 'Tom', people: [] });
  await expect(movies).resolves.toEqual({ query: 'Title', movies: [] });
  expect(fetcher.mock.calls.map(([url]) => url)).toEqual(['/api/v1/guest-session', '/api/v1/people/search?query=Tom', '/api/v1/movies/search?query=Title']);
});
test('suggestions share the bootstrap and post to the suggestions endpoint', async () => {
  const fetcher = jest.fn((url: RequestInfo | URL) => Promise.resolve(url === '/api/v1/guest-session'
    ? { ok: true, headers: new Headers({ 'X-Lumiere-Guest-Created': 'false' }) } as Response
    : { ok: true, json: async () => ({ movies: [] }) } as Response));
  const container = createContainer(fetcher);
  await expect(container.suggestMovies.execute(new AbortController().signal)).resolves.toEqual([]);
  expect(fetcher.mock.calls.map(([url]) => url)).toEqual(['/api/v1/guest-session', '/api/v1/movies/suggestions']);
});

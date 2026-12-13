import { MovieDetailsFailed } from '../../../domain/errors';
import { FakeSessions } from '../../../test-utils/fakes/following';
import { HttpMovieDetailsRepository } from './movie-details-repository';

const payload = {
  id: 550, title: 'Bullet Train', overview: 'Assassins.', poster_image_url: 'https://image.tmdb.org/t/p/w500/x.jpg', release_date: '2022-08-03',
  credits: [
    { id: 17, provider: 'tmdb', provider_id: 287, name: 'Brad Pitt', profile_image_url: 'https://image.tmdb.org/t/p/w180_and_h180_face/p.jpg', credit_type: 'cast', credit_character: 'Ladybug', credit_order: 0, credit_department: 'Acting', credit_job: null },
    { id: 18, provider: 'tmdb', provider_id: 9999, name: 'David Leitch', profile_image_url: null, credit_type: 'crew', credit_character: null, credit_order: null, credit_department: 'Directing', credit_job: 'Director' },
  ],
};
const signal = () => new AbortController().signal;
const response = (body: unknown = payload, ok = true) => ({ ok, status: ok ? 200 : 500, json: async () => body }) as Response;

it('requests include=credits without no-store and maps every credit field', async () => {
  const fetcher = jest.fn(async (_url: RequestInfo | URL, _init?: RequestInit) => response());
  const details = await new HttpMovieDetailsRepository(fetcher, new FakeSessions()).get(550, signal());
  expect(details).toEqual({
    id: 550, title: 'Bullet Train', overview: 'Assassins.', posterImageUrl: 'https://image.tmdb.org/t/p/w500/x.jpg', releaseDate: '2022-08-03',
    credits: [
      { id: 17, provider: 'tmdb', providerId: 287, name: 'Brad Pitt', profileImageUrl: 'https://image.tmdb.org/t/p/w180_and_h180_face/p.jpg', creditType: 'cast', character: 'Ladybug', order: 0, department: 'Acting', job: null },
      { id: 18, provider: 'tmdb', providerId: 9999, name: 'David Leitch', profileImageUrl: null, creditType: 'crew', character: null, order: null, department: 'Directing', job: 'Director' },
    ],
  });
  const [url, init] = fetcher.mock.calls[0];
  expect(url).toBe('/api/v1/movies/550?include=credits');
  expect(init).toMatchObject({ method: 'GET', credentials: 'same-origin' });
  expect(init).not.toHaveProperty('cache');
});

it('maps a credit with a null id to one without an id, keeping its provider id', async () => {
  const body = { ...payload, credits: [{ ...payload.credits[0], id: null }] };
  const fetcher = jest.fn(async () => response(body));
  const details = await new HttpMovieDetailsRepository(fetcher, new FakeSessions()).get(550, signal());
  expect(details.credits[0]).not.toHaveProperty('id');
  expect(details.credits[0]).toMatchObject({ provider: 'tmdb', providerId: 287 });
});

it.each([
  ['500', response(payload, false)],
  ['schema mismatch', response({ ...payload, credits: [{ ...payload.credits[0], credit_type: 'guest' }] })],
  ['missing credits', response({ ...payload, credits: undefined })],
  ['bad json', { ok: true, status: 200, json: async () => { throw new Error('JSON'); } } as unknown as Response],
])('throws MovieDetailsFailed on %s', async (_kind, reply) => {
  const fetcher = jest.fn(async () => reply);
  await expect(new HttpMovieDetailsRepository(fetcher, new FakeSessions()).get(550, signal())).rejects.toBeInstanceOf(MovieDetailsFailed);
  expect(fetcher).toHaveBeenCalledTimes(1);
});

it('throws MovieDetailsFailed when aborted', async () => {
  const fetcher = jest.fn(() => new Promise<Response>(() => {}));
  const controller = new AbortController();
  const request = new HttpMovieDetailsRepository(fetcher, new FakeSessions()).get(550, controller.signal);
  await Promise.resolve(); controller.abort();
  await expect(request).rejects.toBeInstanceOf(MovieDetailsFailed);
});

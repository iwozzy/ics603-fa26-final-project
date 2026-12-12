import { compareWatchlistMovies, isTmdbTarget, sameWatchlistMovie, watchlistRowKey } from './watchlist';

test('compareWatchlistMovies orders undated first, newest first, then title', () => {
  const movies = [
    { releaseDate: '2013-01-01', title: 'Old' },
    { releaseDate: null, title: 'B' },
    { releaseDate: '2020-05-01', title: 'Zed' },
    { releaseDate: null, title: 'A' },
    { releaseDate: '2020-05-01', title: 'Alpha' },
  ];
  expect([...movies].sort(compareWatchlistMovies).map(m => m.title)).toEqual(['A', 'B', 'Alpha', 'Zed', 'Old']);
});

test('compareWatchlistMovies compares dates within a year and treats equal keys as equal', () => {
  expect(compareWatchlistMovies({ releaseDate: '2020-12-01', title: 'Z' }, { releaseDate: '2020-02-01', title: 'A' })).toBeLessThan(0);
  expect(compareWatchlistMovies({ releaseDate: '2020-02-01', title: 'A' }, { releaseDate: '2020-12-01', title: 'Z' })).toBeGreaterThan(0);
  expect(compareWatchlistMovies({ releaseDate: null, title: 'Same' }, { releaseDate: null, title: 'Same' })).toBe(0);
});

describe('sameWatchlistMovie', () => {
  it('matches by id when both have ids', () => expect(sameWatchlistMovie({ id: 1, providerId: 9 }, { id: 1 })).toBe(true));
  it('falls back to TMDB identity', () => expect(sameWatchlistMovie({ provider: 'tmdb', providerId: 9 }, { id: 1, provider: 'tmdb', providerId: 9 })).toBe(true));
  it('never matches two id-only entries with different ids', () => expect(sameWatchlistMovie({ id: 1 }, { id: 2 })).toBe(false));
  it('never matches entries sharing no identity', () => expect(sameWatchlistMovie({ id: 1 }, { provider: 'tmdb', providerId: 9 })).toBe(false));
  it('ids decide when both are present, even if TMDB ids agree', () => expect(sameWatchlistMovie({ id: 1, provider: 'tmdb', providerId: 9 }, { id: 2, provider: 'tmdb', providerId: 9 })).toBe(false));
});

const facts = { title: 'T', releaseDate: null, posterImageUrl: null, overview: null, seen: false };
test('watchlistRowKey prefers the TMDB key and falls back to the id', () => {
  expect(watchlistRowKey({ ...facts, id: 7, provider: 'tmdb', providerId: 9 })).toBe('tmdb:9');
  expect(watchlistRowKey({ ...facts, id: 7 })).toBe('id:7');
});

test('isTmdbTarget is true only when a TMDB id is present', () => {
  expect(isTmdbTarget({ provider: 'tmdb', providerId: 9 })).toBe(true);
  expect(isTmdbTarget({ id: 7 })).toBe(false);
});

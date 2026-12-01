import { compareWatchlistMovies } from './watchlist';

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

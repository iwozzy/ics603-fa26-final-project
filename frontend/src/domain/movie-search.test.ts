import { InvalidQuery } from './errors';
import { isCatalogMovie, type ExtractedMovieTitle, type MovieSearchCandidate } from './movie-search';
import { isNoteQuery, MAX_MOVIE_QUERY_LENGTH, normalizeMovieQuery, normalizeQuery } from './search';
test('test_movie_query_codepoint_bounds', () => {
  expect(normalizeQuery(' ' + '😀'.repeat(200) + ' ')).toBe('😀'.repeat(200));
  expect(normalizeQuery(" Timothée  O'Neil & 李😀 ")).toBe("Timothée  O'Neil & 李😀");
  for (const raw of ['', '  ', '😀'.repeat(201)]) expect(() => normalizeQuery(raw)).toThrow();
});

test('isNoteQuery counts code points', () => {
  expect(isNoteQuery('a'.repeat(30))).toBe(false);
  expect(isNoteQuery('a'.repeat(31))).toBe(true);
  expect(isNoteQuery('🎬'.repeat(30))).toBe(false);
  expect(isNoteQuery('🎬'.repeat(31))).toBe(true);
});

test('movie queries allow 2000 code points', () => {
  expect(MAX_MOVIE_QUERY_LENGTH).toBe(2000);
  expect(normalizeMovieQuery(' ' + 'é'.repeat(2000) + ' ')).toHaveLength(2000);
  expect(normalizeMovieQuery('😀'.repeat(2000))).toBe('😀'.repeat(2000));
  for (const raw of ['', '  ', 'é'.repeat(2001), '😀'.repeat(2001)]) expect(() => normalizeMovieQuery(raw)).toThrow(InvalidQuery);
});

test('people query limit is unchanged', () => {
  expect(() => normalizeQuery('a'.repeat(201))).toThrow(InvalidQuery);
});

test('isCatalogMovie separates catalog candidates from extracted titles', () => {
  const catalog: MovieSearchCandidate = { provider: 'tmdb', providerId: 1, title: 'Whiplash', releaseDate: null, posterImageUrl: null, overview: null };
  const extracted: ExtractedMovieTitle = { provider: null, providerId: null, title: 'Whiplash', releaseDate: null, posterImageUrl: null, overview: null };
  expect(isCatalogMovie(catalog)).toBe(true);
  expect(isCatalogMovie(extracted)).toBe(false);
});

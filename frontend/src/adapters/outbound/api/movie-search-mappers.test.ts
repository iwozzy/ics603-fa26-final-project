import { mapMovieSearchResult, mapSuggestedMovies } from './movie-search-mappers';
const movie = { provider: 'tmdb', provider_id: 122906, title: 'About Time', release_date: '2013-11-08', poster_image_url: 'https://image.test/a.jpg', overview: 'Complete overview' };
test('maps snake case and required nullable fields', () => {
  expect(mapMovieSearchResult({ query: 'Title', movies: [movie] })).toEqual({ query: 'Title', movies: [{ provider: 'tmdb', providerId: 122906, title: 'About Time', releaseDate: '2013-11-08', posterImageUrl: 'https://image.test/a.jpg', overview: 'Complete overview' }] });
  expect(mapMovieSearchResult({ query: 'Title', movies: [{ ...movie, release_date: null, poster_image_url: null, overview: null }] }).movies[0]).toMatchObject({ releaseDate: null, posterImageUrl: null, overview: null });
});
test('a payload with release_year but no release_date fails to parse', () => {
  const { release_date: _omitted, ...rest } = movie;
  expect(() => mapMovieSearchResult({ query: 'Title', movies: [{ ...rest, release_year: 2013 }] })).toThrow();
});
test('test_movie_200_emoji_query_survives_generated_response_validation', () => {
  expect(mapMovieSearchResult({ query: '😀'.repeat(200), movies: [] }).query).toBe('😀'.repeat(200));
});
test.each([['provider_id', true], ['provider_id', '42'], ['provider_id', 0], ['provider_id', -1], ['provider_id', 1.5], ['provider_id', 2 ** 53], ['release_date', 2013], ['release_date', '2013'], ['release_date', '2013-13-01'], ['provider', 'other'], ['title', ''], ['overview', undefined], ['poster_image_url', undefined], ['release_date', undefined]])('rejects invalid %s %s', (field, value) => {
  expect(() => mapMovieSearchResult({ query: 'Title', movies: [{ ...movie, [field]: value }] })).toThrow();
});
test.each([null, {}, { query: 'Title', movies: Array(8).fill(movie) }, { query: 'Title', movies: null }, { query: '😀'.repeat(2001), movies: [] }])('rejects malformed result %s', value => {
  expect(() => mapMovieSearchResult(value)).toThrow();
});

const NOTE = '> movies ive seen - the truman show - whiplash — sooo stressful - parasite';
const row = (providerId: number) => ({ ...movie, provider_id: providerId });
test('note response maps catalog rows and ignores extracted titles', () => {
  const result = mapMovieSearchResult({ query: NOTE, movies: [row(1)], extracted_titles: ['Whiplash'] });
  expect(result).toEqual({ query: NOTE, movies: [expect.objectContaining({ providerId: 1 })] });
});
test('typed response without extracted_titles parses', () => {
  expect(mapMovieSearchResult({ query: 'q', movies: [row(1)] }).movies).toHaveLength(1);
});
test.each([['provider_id'], ['provider']])('a row without %s is rejected', field => {
  expect(() => mapMovieSearchResult({ query: NOTE, movies: [{ ...row(1), [field]: null }] })).toThrow();
});
test('accepts note queries up to 2000 code points and seven rows', () => {
  expect(mapMovieSearchResult({ query: '😀'.repeat(2000), movies: Array(7).fill(movie) }).movies).toHaveLength(7);
  expect(() => mapMovieSearchResult({ query: '😀'.repeat(2001), movies: [] })).toThrow();
});
test('photo response without query maps to an undefined query', () => {
  const result = mapMovieSearchResult({ movies: [row(1)], extracted_titles: ['About Time'] });
  expect(result.query).toBeUndefined();
  expect('query' in result).toBe(false);
  expect(result.movies).toEqual([expect.objectContaining({ providerId: 1 })]);
});
test.each([' Title', 'Title ', ''])('a present query must still be normalized (%j)', query => {
  expect(() => mapMovieSearchResult({ query, movies: [] })).toThrow();
});

describe('mapSuggestedMovies', () => {
  test('maps up to three rows', () => {
    expect(mapSuggestedMovies({ movies: [movie, row(2), row(3)] })).toEqual([
      { provider: 'tmdb', providerId: 122906, title: 'About Time', releaseDate: '2013-11-08', posterImageUrl: 'https://image.test/a.jpg', overview: 'Complete overview' },
      expect.objectContaining({ providerId: 2 }),
      expect.objectContaining({ providerId: 3 }),
    ]);
    expect(mapSuggestedMovies({ movies: [] })).toEqual([]);
  });
  test.each([null, {}, { movies: null }, { movies: [movie, row(2), row(3), row(4)] }, { movies: [{ ...movie, provider_id: 0 }] }])('rejects %s', value => {
    expect(() => mapSuggestedMovies(value)).toThrow();
  });
});

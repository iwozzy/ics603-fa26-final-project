import { mapMovieSearchResult } from './movie-search-mappers';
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
test.each([null, {}, { query: 'Title', movies: Array(21).fill(movie) }, { query: 'Title', movies: null }, { query: '😀'.repeat(201), movies: [] }])('rejects malformed result %s', value => {
  expect(() => mapMovieSearchResult(value)).toThrow();
});

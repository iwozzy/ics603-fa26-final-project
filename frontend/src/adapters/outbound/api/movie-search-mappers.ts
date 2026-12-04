import * as z from 'zod';
import type { MovieSearchItem, MovieSearchResult } from '../../../domain/movie-search';
import { normalizeMovieQuery } from '../../../domain/search';
import { zSearchMoviesResponse } from './generated/zod.gen';

// OpenAPI counts code points, while Zod's string length counts UTF-16 units.
const responseSchema = zSearchMoviesResponse.extend({ query: z.string().refine(value => {
  try { return normalizeMovieQuery(value) === value; } catch { return false; }
}) });
type MovieRow = z.infer<typeof responseSchema>['movies'][number];
function mapMovie(movie: MovieRow): MovieSearchItem {
  if (movie.provider === null || movie.provider_id === null) {
    return { provider: null, providerId: null, title: movie.title, releaseDate: null, posterImageUrl: null, overview: null };
  }
  return {
    provider: movie.provider, providerId: movie.provider_id, title: movie.title,
    releaseDate: movie.release_date, posterImageUrl: movie.poster_image_url, overview: movie.overview,
  };
}
export function mapMovieSearchResult(value: unknown): MovieSearchResult {
  const dto = responseSchema.parse(value);
  return { query: dto.query, movies: dto.movies.map(mapMovie) };
}

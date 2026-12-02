import * as z from 'zod';
import type { MovieSearchResult } from '../../../domain/movie-search';
import { normalizeQuery } from '../../../domain/search';
import { zSearchMoviesResponse } from './generated/zod.gen';

// OpenAPI counts code points, while Zod's string length counts UTF-16 units.
const responseSchema = zSearchMoviesResponse.extend({ query: z.string().refine(value => {
  try { return normalizeQuery(value) === value; } catch { return false; }
}) });
export function mapMovieSearchResult(value: unknown): MovieSearchResult {
  const dto = responseSchema.parse(value);
  return { query: dto.query, movies: dto.movies.map(movie => ({
    provider: movie.provider, providerId: movie.provider_id, title: movie.title,
    releaseDate: movie.release_date, posterImageUrl: movie.poster_image_url, overview: movie.overview,
  })) };
}

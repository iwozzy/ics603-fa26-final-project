import * as z from 'zod';
import type { MovieSearchCandidate, MovieSearchResult } from '../../../domain/movie-search';
import { normalizeMovieQuery } from '../../../domain/search';
import { zSearchMoviesResponse, zSuggestMoviesResponse } from './generated/zod.gen';

// OpenAPI counts code points, while Zod's string length counts UTF-16 units.
// Photo responses omit query.
const responseSchema = zSearchMoviesResponse.extend({ query: z.string().refine(value => {
  try { return normalizeMovieQuery(value) === value; } catch { return false; }
}).optional() });
type MovieRow = z.infer<typeof responseSchema>['movies'][number];
function mapMovie(movie: MovieRow): MovieSearchCandidate {
  return {
    provider: movie.provider, providerId: movie.provider_id, title: movie.title,
    releaseDate: movie.release_date, posterImageUrl: movie.poster_image_url, overview: movie.overview,
  };
}
// extracted_titles is accepted by the schema but not used by the app yet.
export function mapMovieSearchResult(value: unknown): MovieSearchResult {
  const dto = responseSchema.parse(value);
  const movies = dto.movies.map(mapMovie);
  return dto.query === undefined ? { movies } : { query: dto.query, movies };
}
export function mapSuggestedMovies(value: unknown): readonly MovieSearchCandidate[] {
  return zSuggestMoviesResponse.parse(value).movies.map(mapMovie);
}

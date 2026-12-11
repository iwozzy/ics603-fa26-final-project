import type { MovieSearchCandidate } from './movie-search';
export type WatchlistMovie = MovieSearchCandidate & { readonly seen: boolean; readonly id?: number };
export interface WatchlistSnapshot { readonly movies: readonly WatchlistMovie[]; readonly limit: number; }
export type MovieIdentity = Pick<MovieSearchCandidate, 'provider' | 'providerId'>;
export function movieKey(movie: MovieIdentity): string { return movie.provider + ':' + movie.providerId; }
/** Watchlist order: undated first, then releaseDate descending (ISO strings), then title by code point. */
export function compareWatchlistMovies(a: Pick<WatchlistMovie, 'releaseDate' | 'title'>, b: Pick<WatchlistMovie, 'releaseDate' | 'title'>): number {
  if (a.releaseDate !== b.releaseDate) {
    if (a.releaseDate === null) return -1;
    if (b.releaseDate === null) return 1;
    return a.releaseDate > b.releaseDate ? -1 : 1;
  }
  return a.title < b.title ? -1 : a.title > b.title ? 1 : 0;
}

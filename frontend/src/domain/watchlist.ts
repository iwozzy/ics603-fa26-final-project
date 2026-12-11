import type { MovieSearchCandidate } from './movie-search';
export type MovieIdentity = Pick<MovieSearchCandidate, 'provider' | 'providerId'>;
/** A movie already stored by the application, addressed by its application id. */
export interface StoredMovieRef { readonly id: number }
export type WatchlistTarget = MovieIdentity | StoredMovieRef;
export interface MovieFacts { readonly title: string; readonly releaseDate: string | null; readonly posterImageUrl: string | null; readonly overview: string | null }
/** Search saves a TMDB candidate; the movie details modal saves a stored movie by id. */
export type SaveableMovie = MovieSearchCandidate | (StoredMovieRef & MovieFacts);
/**
 * Confirmed entries carry both identities. A pending entry has only the identity it
 * was saved with: TMDB from search, the application id from the movie details modal.
 */
export type WatchlistMovie = MovieFacts & { readonly seen: boolean } & (
  | { readonly id?: number; readonly provider: 'tmdb'; readonly providerId: number }
  | { readonly id: number; readonly provider?: undefined; readonly providerId?: undefined });
export interface WatchlistSnapshot { readonly movies: readonly WatchlistMovie[]; readonly limit: number; }
type Identities = { readonly id?: number; readonly provider?: 'tmdb'; readonly providerId?: number };
export function movieKey(movie: MovieIdentity): string { return movie.provider + ':' + movie.providerId; }
/** Same movie: by application id when both have one, otherwise by TMDB identity; no shared identity never matches. */
export function sameWatchlistMovie(a: Identities, b: Identities): boolean {
  if (a.id !== undefined && b.id !== undefined) return a.id === b.id;
  return a.providerId !== undefined && b.providerId !== undefined && a.provider === b.provider && a.providerId === b.providerId;
}
export function isTmdbTarget(target: WatchlistTarget): target is MovieIdentity {
  return 'providerId' in target && target.providerId !== undefined;
}
/** Stable row key: the TMDB key whenever the entry has one (every confirmed entry), else the application id. */
export function watchlistRowKey(movie: WatchlistMovie): string {
  return movie.providerId !== undefined ? movieKey({ provider: 'tmdb', providerId: movie.providerId }) : 'id:' + movie.id;
}
/** Watchlist order: undated first, then releaseDate descending (ISO strings), then title by code point. */
export function compareWatchlistMovies(a: Pick<WatchlistMovie, 'releaseDate' | 'title'>, b: Pick<WatchlistMovie, 'releaseDate' | 'title'>): number {
  if (a.releaseDate !== b.releaseDate) {
    if (a.releaseDate === null) return -1;
    if (b.releaseDate === null) return 1;
    return a.releaseDate > b.releaseDate ? -1 : 1;
  }
  return a.title < b.title ? -1 : a.title > b.title ? 1 : 0;
}

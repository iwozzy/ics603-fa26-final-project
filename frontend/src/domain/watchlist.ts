import type { MovieSearchCandidate } from './movie-search';
export type WatchlistMovie = MovieSearchCandidate & { readonly seen: boolean };
export interface WatchlistSnapshot { readonly movies: readonly WatchlistMovie[]; readonly limit: number; }
export type MovieIdentity = Pick<MovieSearchCandidate, 'provider' | 'providerId'>;
export function movieKey(movie: MovieIdentity): string { return movie.provider + ':' + movie.providerId; }

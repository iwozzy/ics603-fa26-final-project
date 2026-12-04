import type { MovieSearchRepository } from '../../application/ports/movie-search-repository';
import type { ExtractedMovieTitle, MovieSearchCandidate, MovieSearchResult } from '../../domain/movie-search';
export class DeferredMovieRepository implements MovieSearchRepository {
  readonly calls: { query: string; signal: AbortSignal; resolve(value: MovieSearchResult): void; reject(error: Error): void }[] = [];
  search(query: string, signal: AbortSignal): Promise<MovieSearchResult> { return new Promise((resolve, reject) => { this.calls.push({ query, signal, resolve, reject }); }); }
}
export function movieResult(query: string): MovieSearchResult & { readonly movies: readonly MovieSearchCandidate[] } { return { query, movies: [{ provider: 'tmdb', providerId: 122906, title: query, releaseDate: '2013-01-01', posterImageUrl: null, overview: null }] }; }
export function extractedTitle(title: string): ExtractedMovieTitle { return { provider: null, providerId: null, title, releaseDate: null, posterImageUrl: null, overview: null }; }

import type { MovieSearchRepository } from '../../application/ports/movie-search-repository';
import type { MovieSearchCandidate, MovieSearchResult } from '../../domain/movie-search';
export class DeferredMovieRepository implements MovieSearchRepository {
  readonly calls: { query: string; signal: AbortSignal; resolve(value: MovieSearchResult): void; reject(error: Error): void }[] = [];
  readonly photoCalls: { image: Blob; signal: AbortSignal; resolve(value: MovieSearchResult): void; reject(error: Error): void }[] = [];
  search(query: string, signal: AbortSignal): Promise<MovieSearchResult> { return new Promise((resolve, reject) => { this.calls.push({ query, signal, resolve, reject }); }); }
  searchPhoto(image: Blob, signal: AbortSignal): Promise<MovieSearchResult> { return new Promise((resolve, reject) => { this.photoCalls.push({ image, signal, resolve, reject }); }); }
}
export function movieResult(query: string): MovieSearchResult & { readonly movies: readonly MovieSearchCandidate[] } { return { query, movies: [{ provider: 'tmdb', providerId: 122906, title: query, releaseDate: '2013-01-01', posterImageUrl: null, overview: null }] }; }

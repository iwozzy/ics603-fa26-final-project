import type { MovieSearchResult } from '../../domain/movie-search';
export interface MovieSearchRepository {
  search(query: string, signal: AbortSignal): Promise<MovieSearchResult>;
  searchPhoto(image: Blob, signal: AbortSignal): Promise<MovieSearchResult>;
}

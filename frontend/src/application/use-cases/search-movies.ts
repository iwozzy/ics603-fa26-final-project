import { normalizeMovieQuery } from '../../domain/search';
import type { MovieSearchResult } from '../../domain/movie-search';
import type { MovieSearchRepository } from '../ports/movie-search-repository';
export class SearchMovies {
  constructor(private readonly repository: MovieSearchRepository) {}
  async execute(rawQuery: string, signal: AbortSignal): Promise<MovieSearchResult> { return this.repository.search(normalizeMovieQuery(rawQuery), signal); }
}

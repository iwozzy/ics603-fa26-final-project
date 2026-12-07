import { InvalidQuery } from '../../domain/errors';
import { MAX_PHOTO_BYTES } from '../../domain/movie-photo';
import { normalizeMovieQuery } from '../../domain/search';
import type { MovieSearchResult } from '../../domain/movie-search';
import type { MovieSearchRepository } from '../ports/movie-search-repository';
export class SearchMovies {
  constructor(private readonly repository: MovieSearchRepository) {}
  async execute(rawQuery: string, signal: AbortSignal): Promise<MovieSearchResult> { return this.repository.search(normalizeMovieQuery(rawQuery), signal); }
  async executePhoto(image: Blob, signal: AbortSignal): Promise<MovieSearchResult> {
    if (image.size === 0 || image.size > MAX_PHOTO_BYTES) throw new InvalidQuery();
    return this.repository.searchPhoto(image, signal);
  }
}

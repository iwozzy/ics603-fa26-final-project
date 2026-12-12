import type { MovieDetailsRepository } from '../ports/movie-details-repository';
export class GetMovieDetails {
  constructor(private readonly repository: MovieDetailsRepository) {}
  execute(id: number, signal: AbortSignal) { return this.repository.get(id, signal); }
}

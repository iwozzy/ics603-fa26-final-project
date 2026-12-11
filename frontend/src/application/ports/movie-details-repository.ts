import type { MovieDetails } from '../../domain/movie-details';
export interface MovieDetailsRepository {
  get(id: number, signal: AbortSignal): Promise<MovieDetails>;
}

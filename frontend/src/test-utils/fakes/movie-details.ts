import type { MovieDetailsRepository } from '../../application/ports/movie-details-repository';
import type { MovieCredit, MovieDetails } from '../../domain/movie-details';

/** A credit's provider id is 1000 + its id, matching `person(1000 + id)` in the following fakes. */
export const castCredit = (id: number, character: string | null, order: number | null = null): MovieCredit =>
  ({ id, provider: 'tmdb', providerId: 1000 + id, name: 'Person ' + id, profileImageUrl: null, creditType: 'cast', character, order, department: 'Acting', job: null });
export const crewCredit = (id: number, job: string | null): MovieCredit =>
  ({ id, provider: 'tmdb', providerId: 1000 + id, name: 'Person ' + id, profileImageUrl: null, creditType: 'crew', character: null, order: null, department: 'Crew', job });
export const movieDetails = (id: number, credits: readonly MovieCredit[] = []): MovieDetails =>
  ({ id, title: 'Movie ' + id, overview: null, posterImageUrl: null, releaseDate: '2022-08-03', credits });

/** Movie details repository whose every call waits for the test to settle it. */
export class DeferredMovieDetails implements MovieDetailsRepository {
  readonly calls: { id: number; signal: AbortSignal; resolve(value: MovieDetails): void; reject(error: Error): void }[] = [];
  get(id: number, signal: AbortSignal): Promise<MovieDetails> { return new Promise((resolve, reject) => this.calls.push({ id, signal, resolve, reject })); }
}

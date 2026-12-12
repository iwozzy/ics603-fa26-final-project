import type { GuestSessionRepository } from '../../../application/ports/guest-session-repository';
import type { MovieDetailsRepository } from '../../../application/ports/movie-details-repository';
import { MovieDetailsFailed } from '../../../domain/errors';
import type { MovieDetails } from '../../../domain/movie-details';
import type { GetMovieDetailsData } from './generated/types.gen';
import { mapMovieDetails } from './movie-details-mappers';
import { withDeadline } from './transport';

const include: NonNullable<GetMovieDetailsData['query']>['include'] = 'credits';

export class HttpMovieDetailsRepository implements MovieDetailsRepository {
  constructor(private readonly fetchImpl: typeof fetch, private readonly sessions: GuestSessionRepository) {}
  async get(id: number, signal: AbortSignal): Promise<MovieDetails> {
    try {
      return await withDeadline(signal, async combined => {
        await this.sessions.ensure(combined);
        if (combined.aborted) throw new MovieDetailsFailed();
        // No cache override: the server's private max-age=300 serves repeat opens.
        const response = await this.fetchImpl(`/api/v1/movies/${id}?include=${include}`, { method: 'GET', credentials: 'same-origin', signal: combined });
        if (!response.ok) throw new MovieDetailsFailed();
        return mapMovieDetails(await response.json());
      });
    } catch { throw new MovieDetailsFailed(); }
  }
}

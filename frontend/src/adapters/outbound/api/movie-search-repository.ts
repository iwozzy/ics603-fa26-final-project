import type { GuestSessionRepository } from '../../../application/ports/guest-session-repository';
import type { MovieSearchRepository } from '../../../application/ports/movie-search-repository';
import { SearchFailed } from '../../../domain/errors';
import type { MovieSearchResult } from '../../../domain/movie-search';
import { mapMovieSearchResult } from './movie-search-mappers';
import { withDeadline } from './transport';

export class HttpMovieSearchRepository implements MovieSearchRepository {
  constructor(private readonly fetchImpl: typeof fetch, private readonly sessions: GuestSessionRepository) {}
  async search(query: string, signal: AbortSignal): Promise<MovieSearchResult> {
    try {
      return await withDeadline(signal, async combined => {
        await this.sessions.ensure(combined);
        if (combined.aborted) throw new SearchFailed();
        const response = await this.fetchImpl('/api/v1/movies/search?query=' + encodeURIComponent(query), { credentials: 'same-origin', signal: combined });
        if (!response.ok) throw new SearchFailed();
        return mapMovieSearchResult(await response.json());
      });
    } catch {
      if (!signal.aborted) this.sessions.invalidate();
      throw new SearchFailed();
    }
  }
}

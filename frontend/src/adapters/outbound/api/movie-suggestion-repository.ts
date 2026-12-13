import type { GuestSessionRepository } from '../../../application/ports/guest-session-repository';
import type { MovieSuggestionRepository } from '../../../application/ports/movie-suggestion-repository';
import { SearchFailed } from '../../../domain/errors';
import type { MovieSearchCandidate } from '../../../domain/movie-search';
import { mapSuggestedMovies } from './movie-search-mappers';
import { withDeadline } from './transport';

// Outlasts the backend's 35 s suggestion deadline (20 s model, 10 s TMDB, margin).
export const SUGGEST_MOVIES_DEADLINE_MS = 40_000;

export class HttpMovieSuggestionRepository implements MovieSuggestionRepository {
  constructor(private readonly fetchImpl: typeof fetch, private readonly sessions: GuestSessionRepository) {}
  async suggest(signal: AbortSignal): Promise<readonly MovieSearchCandidate[]> {
    try {
      return await withDeadline(signal, async combined => {
        await this.sessions.ensure(combined);
        if (combined.aborted) throw new SearchFailed();
        const response = await this.fetchImpl('/api/v1/movies/suggestions', { method: 'POST', credentials: 'same-origin', signal: combined });
        if (!response.ok) throw new SearchFailed();
        return mapSuggestedMovies(await response.json());
      }, SUGGEST_MOVIES_DEADLINE_MS);
    } catch {
      if (!signal.aborted) this.sessions.invalidate();
      throw new SearchFailed();
    }
  }
}

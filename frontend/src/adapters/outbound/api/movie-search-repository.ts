import type { GuestSessionRepository } from '../../../application/ports/guest-session-repository';
import type { MovieSearchRepository } from '../../../application/ports/movie-search-repository';
import { SearchFailed } from '../../../domain/errors';
import type { MovieSearchResult } from '../../../domain/movie-search';
import { isNoteQuery } from '../../../domain/search';
import { mapMovieSearchResult } from './movie-search-mappers';
import { withDeadline } from './transport';

// Pasted notes wait on the backend's 35 s LLM deadline; typed titles keep 8 s.
const NOTE_SEARCH_DEADLINE_MS = 40_000;
const SEARCH_DEADLINE_MS = 8000;
// Photos: the backend's 60 s upload limit plus its 45 s search deadline, plus margin.
const PHOTO_SEARCH_DEADLINE_MS = 110_000;

export class HttpMovieSearchRepository implements MovieSearchRepository {
  constructor(private readonly fetchImpl: typeof fetch, private readonly sessions: GuestSessionRepository) {}
  search(query: string, signal: AbortSignal): Promise<MovieSearchResult> {
    return this.request('/api/v1/movies/search?query=' + encodeURIComponent(query), {}, signal, isNoteQuery(query) ? NOTE_SEARCH_DEADLINE_MS : SEARCH_DEADLINE_MS);
  }
  searchPhoto(image: Blob, signal: AbortSignal): Promise<MovieSearchResult> {
    // The browser sets the multipart Content-Type with its boundary.
    const body = new FormData();
    body.append('image', image);
    return this.request('/api/v1/movies/search', { method: 'POST', body }, signal, PHOTO_SEARCH_DEADLINE_MS);
  }
  private async request(url: string, init: RequestInit, signal: AbortSignal, deadlineMs: number): Promise<MovieSearchResult> {
    try {
      return await withDeadline(signal, async combined => {
        await this.sessions.ensure(combined);
        if (combined.aborted) throw new SearchFailed();
        const response = await this.fetchImpl(url, { ...init, credentials: 'same-origin', signal: combined });
        if (!response.ok) throw new SearchFailed();
        return mapMovieSearchResult(await response.json());
      }, deadlineMs);
    } catch {
      if (!signal.aborted) this.sessions.invalidate();
      throw new SearchFailed();
    }
  }
}

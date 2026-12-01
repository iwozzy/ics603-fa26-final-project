import type { GuestSessionRepository } from '../../../application/ports/guest-session-repository';
import type { WatchlistRepository } from '../../../application/ports/watchlist-repository';
import { WatchlistFailed } from '../../../domain/errors';
import type { MovieIdentity, WatchlistSnapshot } from '../../../domain/watchlist';
import { zSaveMovieRequest } from './generated/zod.gen';
import { withDeadline } from './transport';
import { mapWatchlistSnapshot } from './watchlist-mappers';

export class HttpWatchlistRepository implements WatchlistRepository {
  constructor(private readonly fetchImpl: typeof fetch, private readonly sessions: GuestSessionRepository) {}
  async save(identity: MovieIdentity, seen: boolean, signal: AbortSignal): Promise<WatchlistSnapshot> {
    try {
      const body = zSaveMovieRequest.parse({ provider: identity.provider, provider_id: identity.providerId, seen });
      return await withDeadline(signal, async combined => {
        await this.sessions.ensure(combined);
        if (combined.aborted) throw new WatchlistFailed();
        const response = await this.fetchImpl('/api/v1/watchlist', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), credentials: 'same-origin', signal: combined });
        if (!response.ok) throw new WatchlistFailed();
        return mapWatchlistSnapshot(await response.json());
      });
    } catch { throw new WatchlistFailed(); }
  }
}

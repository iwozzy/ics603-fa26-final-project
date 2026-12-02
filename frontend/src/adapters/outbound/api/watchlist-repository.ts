import type { GuestSessionRepository } from '../../../application/ports/guest-session-repository';
import type { WatchlistRepository } from '../../../application/ports/watchlist-repository';
import { WatchlistFailed } from '../../../domain/errors';
import type { MovieIdentity, WatchlistSnapshot } from '../../../domain/watchlist';
import { zRemoveMovieRequest, zSaveMovieRequest } from './generated/zod.gen';
import { withDeadline } from './transport';
import { mapWatchlistSnapshot } from './watchlist-mappers';

const json = { 'Content-Type': 'application/json' };
async function requireNoContent(response: Response): Promise<void> {
  if (response.status !== 204) throw new WatchlistFailed();
}

export class HttpWatchlistRepository implements WatchlistRepository {
  constructor(private readonly fetchImpl: typeof fetch, private readonly sessions: GuestSessionRepository) {}
  async save(identity: MovieIdentity, seen: boolean, signal: AbortSignal): Promise<WatchlistSnapshot> {
    try {
      const body = zSaveMovieRequest.parse({ provider: identity.provider, provider_id: identity.providerId, seen });
      return await this.transport(signal, { method: 'POST', headers: json, body: JSON.stringify(body) },
        async response => mapWatchlistSnapshot(await response.json()));
    } catch { throw new WatchlistFailed(); }
  }
  async remove(identity: MovieIdentity, signal: AbortSignal): Promise<void> {
    try {
      const body = zRemoveMovieRequest.parse({ provider: identity.provider, provider_id: identity.providerId });
      await this.transport(signal, { method: 'DELETE', headers: json, body: JSON.stringify(body) }, requireNoContent);
    } catch { throw new WatchlistFailed(); }
  }
  async setSeen(identity: MovieIdentity, seen: boolean, signal: AbortSignal): Promise<void> {
    try {
      const body = zSaveMovieRequest.parse({ provider: identity.provider, provider_id: identity.providerId, seen });
      await this.transport(signal, { method: 'PATCH', headers: json, body: JSON.stringify(body) }, requireNoContent);
    } catch { throw new WatchlistFailed(); }
  }
  private async transport<T>(signal: AbortSignal, init: RequestInit, read: (response: Response) => Promise<T>): Promise<T> {
    try {
      return await withDeadline(signal, async combined => {
        await this.sessions.ensure(combined);
        if (combined.aborted) throw new WatchlistFailed();
        const response = await this.fetchImpl('/api/v1/watchlist', { ...init, credentials: 'same-origin', signal: combined });
        if (!response.ok) throw new WatchlistFailed();
        return read(response);
      });
    } catch { throw new WatchlistFailed(); }
  }
}

import type { GuestSessionRepository } from '../../../application/ports/guest-session-repository';
import type { WatchlistRepository } from '../../../application/ports/watchlist-repository';
import { WatchlistFailed } from '../../../domain/errors';
import { isTmdbTarget, type WatchlistSnapshot, type WatchlistTarget } from '../../../domain/watchlist';
import { zRemoveMovieByIdRequest, zRemoveMovieRequest, zSaveMovieByIdRequest, zSaveMovieRequest } from './generated/zod.gen';
import { withDeadline } from './transport';
import { mapWatchlistSnapshot } from './watchlist-mappers';

const json = { 'Content-Type': 'application/json' };
// The TMDB form whenever the target has one; otherwise the stored movie's application id.
function saveBody(target: WatchlistTarget, seen: boolean): unknown {
  return isTmdbTarget(target)
    ? zSaveMovieRequest.parse({ provider: target.provider, provider_id: target.providerId, seen })
    : zSaveMovieByIdRequest.parse({ id: target.id, seen });
}
function removeBody(target: WatchlistTarget): unknown {
  return isTmdbTarget(target)
    ? zRemoveMovieRequest.parse({ provider: target.provider, provider_id: target.providerId })
    : zRemoveMovieByIdRequest.parse({ id: target.id });
}
async function requireNoContent(response: Response): Promise<void> {
  if (response.status !== 204) throw new WatchlistFailed();
}

export class HttpWatchlistRepository implements WatchlistRepository {
  constructor(private readonly fetchImpl: typeof fetch, private readonly sessions: GuestSessionRepository) {}
  async save(target: WatchlistTarget, seen: boolean, signal: AbortSignal): Promise<WatchlistSnapshot> {
    try {
      const body = saveBody(target, seen);
      return await this.transport(signal, { method: 'POST', headers: json, body: JSON.stringify(body) },
        async response => mapWatchlistSnapshot(await response.json()));
    } catch { throw new WatchlistFailed(); }
  }
  async remove(target: WatchlistTarget, signal: AbortSignal): Promise<void> {
    try {
      const body = removeBody(target);
      await this.transport(signal, { method: 'DELETE', headers: json, body: JSON.stringify(body) }, requireNoContent);
    } catch { throw new WatchlistFailed(); }
  }
  async setSeen(target: WatchlistTarget, seen: boolean, signal: AbortSignal): Promise<void> {
    try {
      const body = saveBody(target, seen);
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

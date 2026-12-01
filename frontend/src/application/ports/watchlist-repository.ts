import type { MovieIdentity, WatchlistSnapshot } from '../../domain/watchlist';
export interface WatchlistRepository {
  save(identity: MovieIdentity, seen: boolean, signal: AbortSignal): Promise<WatchlistSnapshot>;
}

import type { WatchlistSnapshot, WatchlistTarget } from '../../domain/watchlist';
export interface WatchlistRepository {
  save(target: WatchlistTarget, seen: boolean, signal: AbortSignal): Promise<WatchlistSnapshot>;
  remove(target: WatchlistTarget, signal: AbortSignal): Promise<void>;
  setSeen(target: WatchlistTarget, seen: boolean, signal: AbortSignal): Promise<void>;
}

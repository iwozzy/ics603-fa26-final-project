import type { WatchlistTarget } from '../../domain/watchlist';
import type { WatchlistRepository } from '../ports/watchlist-repository';
export class SaveMovie {
  constructor(private readonly repository: WatchlistRepository) {}
  execute(target: WatchlistTarget, seen: boolean, signal: AbortSignal) { return this.repository.save(target, seen, signal); }
}

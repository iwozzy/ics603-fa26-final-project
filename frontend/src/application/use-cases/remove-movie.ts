import type { WatchlistRepository } from '../ports/watchlist-repository';
import type { WatchlistTarget } from '../../domain/watchlist';

export class RemoveMovie {
  constructor(private readonly repository: WatchlistRepository) {}
  execute(target: WatchlistTarget, signal: AbortSignal): Promise<void> {
    return this.repository.remove(target, signal);
  }
}

import type { WatchlistRepository } from '../ports/watchlist-repository';
import type { WatchlistTarget } from '../../domain/watchlist';

export class SetMovieSeen {
  constructor(private readonly repository: WatchlistRepository) {}
  execute(target: WatchlistTarget, seen: boolean, signal: AbortSignal): Promise<void> {
    return this.repository.setSeen(target, seen, signal);
  }
}

import type { WatchlistRepository } from '../ports/watchlist-repository';
import type { MovieIdentity } from '../../domain/watchlist';

export class RemoveMovie {
  constructor(private readonly repository: WatchlistRepository) {}
  execute(identity: MovieIdentity, signal: AbortSignal): Promise<void> {
    return this.repository.remove(identity, signal);
  }
}

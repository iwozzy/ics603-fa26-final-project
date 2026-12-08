import type { WatchlistRepository } from '../ports/watchlist-repository';
import type { MovieIdentity } from '../../domain/watchlist';

export class SetMovieSeen {
  constructor(private readonly repository: WatchlistRepository) {}
  execute(identity: MovieIdentity, seen: boolean, signal: AbortSignal): Promise<void> {
    return this.repository.setSeen(identity, seen, signal);
  }
}

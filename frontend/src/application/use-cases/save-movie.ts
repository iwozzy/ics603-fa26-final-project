import type { MovieIdentity } from '../../domain/watchlist';
import type { WatchlistRepository } from '../ports/watchlist-repository';
export class SaveMovie {
  constructor(private readonly repository: WatchlistRepository) {}
  execute(identity: MovieIdentity, seen: boolean, signal: AbortSignal) { return this.repository.save(identity, seen, signal); }
}

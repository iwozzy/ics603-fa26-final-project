import type { MovieSuggestionRepository } from '../../application/ports/movie-suggestion-repository';
import type { MovieSearchCandidate } from '../../domain/movie-search';
export class DeferredSuggestionRepository implements MovieSuggestionRepository {
  readonly calls: { signal: AbortSignal; resolve(value: readonly MovieSearchCandidate[]): void; reject(error: Error): void }[] = [];
  suggest(signal: AbortSignal): Promise<readonly MovieSearchCandidate[]> { return new Promise((resolve, reject) => { this.calls.push({ signal, resolve, reject }); }); }
}

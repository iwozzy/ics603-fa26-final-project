import type { MovieSearchCandidate } from '../../domain/movie-search';
export interface MovieSuggestionRepository {
  suggest(signal: AbortSignal): Promise<readonly MovieSearchCandidate[]>;
}

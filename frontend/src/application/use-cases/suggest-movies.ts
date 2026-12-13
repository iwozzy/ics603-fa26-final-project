import type { MovieSearchCandidate } from '../../domain/movie-search';
import type { MovieSuggestionRepository } from '../ports/movie-suggestion-repository';
// The server builds the prompt from the guest's follows and watchlist; the browser sends nothing.
export class SuggestMovies {
  constructor(private readonly repository: MovieSuggestionRepository) {}
  execute(signal: AbortSignal): Promise<readonly MovieSearchCandidate[]> { return this.repository.suggest(signal); }
}

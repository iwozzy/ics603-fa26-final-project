import type { MovieSearchCandidate } from '../../../domain/movie-search';
import { sameWatchlistMovie } from '../../../domain/watchlist';
import { MovieSearchRow } from './MovieSearchRow';
import { RevealActionList } from './RevealActionList';
import type { RevealAction } from './RevealActionRow';
import { useProfile } from './useProfile';

/** `testIdPrefix` keeps row ids unique when search and suggestions are both mounted in retained screens. */
export function MovieSearchResults({ movies, resultSetKey, active = true, testIdPrefix = 'movie-search-result-' }: { movies: readonly MovieSearchCandidate[]; resultSetKey: string; active?: boolean; testIdPrefix?: string }) {
  const { state: { watchlist }, save } = useProfile();
  const actionsFor = (movie: MovieSearchCandidate): readonly RevealAction[] => {
    if (watchlist.confirmed === null) return [];
    const seen: RevealAction = { kind: 'button', label: 'Seen?', tone: 'primary', onActivate: () => { save(movie, true); } };
    const entry = watchlist.movies.find(saved => sameWatchlistMovie(saved, movie));
    if (!entry) return watchlist.canSave ? [{ kind: 'button', label: 'Add +', tone: 'primary', onActivate: () => { save(movie, false); } }, seen] : [];
    return [{ kind: 'status', label: 'Added' }, entry.seen ? { kind: 'status', label: 'Seen' } : seen];
  };
  return <RevealActionList active={active} items={movies} resultSetKey={resultSetKey} actionsFor={actionsFor}
    rowIdFor={(_movie, position) => resultSetKey + ':' + position} testIdFor={(_movie, position) => testIdPrefix + position}
    renderContent={(movie, group, revealed) => <MovieSearchRow movie={movie} actionGroup={group} actionsRevealed={revealed} />} />;
}

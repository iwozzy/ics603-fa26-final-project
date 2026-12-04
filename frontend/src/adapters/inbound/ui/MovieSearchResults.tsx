import { isCatalogMovie, type MovieSearchItem } from '../../../domain/movie-search';
import { movieKey } from '../../../domain/watchlist';
import { MovieSearchRow } from './MovieSearchRow';
import { RevealActionList } from './RevealActionList';
import type { RevealAction } from './RevealActionRow';
import { useProfile } from './useProfile';

export function MovieSearchResults({ movies, resultSetKey, active = true }: { movies: readonly MovieSearchItem[]; resultSetKey: string; active?: boolean }) {
  const { state: { watchlist }, save } = useProfile();
  const saved = new Map(watchlist.movies.map(movie => [movieKey(movie), movie]));
  const actionsFor = (movie: MovieSearchItem): readonly RevealAction[] => {
    // Titles extracted from a pasted note have no catalog identity to save.
    if (!isCatalogMovie(movie) || watchlist.confirmed === null) return [];
    const seen: RevealAction = { kind: 'button', label: 'Seen?', onActivate: () => { save(movie, true); } };
    const entry = saved.get(movieKey(movie));
    if (!entry) return watchlist.canSave ? [{ kind: 'button', label: 'Add +', onActivate: () => { save(movie, false); } }, seen] : [];
    return [{ kind: 'status', label: 'Added' }, entry.seen ? { kind: 'status', label: 'Seen ✔' } : seen];
  };
  return <RevealActionList active={active} items={movies} resultSetKey={resultSetKey} actionsFor={actionsFor}
    rowIdFor={(_movie, position) => resultSetKey + ':' + position} testIdFor={(_movie, position) => 'movie-search-result-' + position}
    renderContent={(movie, group) => <MovieSearchRow movie={movie} actionGroup={group} />} />;
}

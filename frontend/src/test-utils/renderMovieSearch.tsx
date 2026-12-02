import { useContext, useState, type PropsWithChildren, type ReactElement } from 'react';
import { render } from '@testing-library/react-native';
import type { MovieSearchRepository } from '../application/ports/movie-search-repository';
import { ProfileStore } from '../application/profile-store';
import { FollowPerson } from '../application/use-cases/follow-person';
import { GetProfile } from '../application/use-cases/get-profile';
import { SaveMovie } from '../application/use-cases/save-movie';
import { RemoveMovie } from '../application/use-cases/remove-movie';
import { SetMovieSeen } from '../application/use-cases/set-movie-seen';
import { SearchMovies } from '../application/use-cases/search-movies';
import { UnfollowPerson } from '../application/use-cases/unfollow-person';
import { MoviesSearchContext } from '../adapters/inbound/ui/MoviesSearchContext';
import { ProfileContext } from '../adapters/inbound/ui/ProfileContext';
import { FakeSessions, profile, snapshot, watchlist } from './fakes/following';
function startedProfileStore() {
  const repository = { unfollow: async () => {}, get: async () => profile(), follow: async () => snapshot(), save: async () => watchlist(), remove: async () => {}, setSeen: async () => {} };
  const store = new ProfileStore(new GetProfile(repository), new FollowPerson(repository), new UnfollowPerson(repository), new SaveMovie(repository), new RemoveMovie(repository), new SetMovieSeen(repository), new FakeSessions());
  store.start();
  return store;
}
/** Provides movie search, and a profile store unless an outer wrapper already does. */
export function moviePortsWrapper(repository: MovieSearchRepository) {
  const searchMovies = new SearchMovies(repository);
  return function Wrapper({ children }: PropsWithChildren) {
    const outer = useContext(ProfileContext);
    const [own] = useState(() => outer ? null : startedProfileStore());
    const movies = <MoviesSearchContext.Provider value={{ searchMovies }}>{children}</MoviesSearchContext.Provider>;
    return own ? <ProfileContext.Provider value={own}>{movies}</ProfileContext.Provider> : movies;
  };
}
export function renderMovieSearch(element: ReactElement, repository: MovieSearchRepository) { return render(element, { wrapper: moviePortsWrapper(repository) }); }

import { ProfileStore } from '../application/profile-store';
import { FollowPerson } from '../application/use-cases/follow-person';
import { UnfollowPerson } from '../application/use-cases/unfollow-person';
import { GetProfile } from '../application/use-cases/get-profile';
import { SaveMovie } from '../application/use-cases/save-movie';
import { RemoveMovie } from '../application/use-cases/remove-movie';
import { SetMovieSeen } from '../application/use-cases/set-movie-seen';
import { FakeSessions, profile, snapshot, watchlist } from './fakes/following';
import { ProfileContext } from '../adapters/inbound/ui/ProfileContext';
import type { PropsWithChildren, ReactElement } from 'react';
import { render } from '@testing-library/react-native';
import type { PeopleSearchRepository } from '../application/ports/people-search-repository';
import { SearchPeople } from '../application/use-cases/search-people';
import { PeopleSearchContext } from '../adapters/inbound/ui/PeopleSearchContext';
export function portsWrapper(repository: PeopleSearchRepository) {
  const searchPeople = new SearchPeople(repository);
  const profileRepository = { unfollow: async () => {}, get: async () => profile(), follow: async () => snapshot(), save: async () => watchlist(), remove: async () => {}, setSeen: async () => {} };
  const profileStore = new ProfileStore(new GetProfile(profileRepository), new FollowPerson(profileRepository), new UnfollowPerson(profileRepository), new SaveMovie(profileRepository), new RemoveMovie(profileRepository), new SetMovieSeen(profileRepository), new FakeSessions());
  profileStore.start();
  return function Wrapper({ children }: PropsWithChildren) { return <PeopleSearchContext.Provider value={{ searchPeople }}><ProfileContext.Provider value={profileStore}>{children}</ProfileContext.Provider></PeopleSearchContext.Provider>; };
}
export function renderWithPorts(element: ReactElement, repository: PeopleSearchRepository) { return render(element, { wrapper: portsWrapper(repository) }); }

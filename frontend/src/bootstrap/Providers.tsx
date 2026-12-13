import { MoviesSearchContext } from '../adapters/inbound/ui/MoviesSearchContext';
import { useState, type PropsWithChildren } from 'react';
import { MovieDetailsContext } from '../adapters/inbound/ui/MovieDetailsContext';
import { MovieSuggestionsContext } from '../adapters/inbound/ui/MovieSuggestionsContext';
import { PeopleSearchContext } from '../adapters/inbound/ui/PeopleSearchContext';
import { ProfileProvider } from '../adapters/inbound/ui/ProfileProvider';
import { TimelineProvider } from '../adapters/inbound/ui/TimelineProvider';
import { createContainer } from './container';
export function Providers({ children }: PropsWithChildren) {
  const [container] = useState(() => createContainer(globalThis.fetch.bind(globalThis)));
  return <PeopleSearchContext.Provider value={container}><MoviesSearchContext.Provider value={container}>
    <MovieDetailsContext.Provider value={container}><MovieSuggestionsContext.Provider value={container}>
      <ProfileProvider store={container.profileStore}>
        <TimelineProvider store={container.timelineStore} sessions={container.sessions}>{children}</TimelineProvider>
      </ProfileProvider>
    </MovieSuggestionsContext.Provider></MovieDetailsContext.Provider>
  </MoviesSearchContext.Provider></PeopleSearchContext.Provider>;
}

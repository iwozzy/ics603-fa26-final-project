import { render } from '@testing-library/react-native';
import type { PropsWithChildren } from 'react';
import { TimelineStore } from '../application/timeline-store';
import { GetMovieDetails } from '../application/use-cases/get-movie-details';
import { ListTimeline } from '../application/use-cases/list-timeline';
import { MovieDetailsContext } from '../adapters/inbound/ui/MovieDetailsContext';
import { ProfileContext } from '../adapters/inbound/ui/ProfileContext';
import { TimelineProvider } from '../adapters/inbound/ui/TimelineProvider';
import TimelineScreen from '../adapters/inbound/ui/TimelineScreen';
import { DeferredFollowing, FakeSessions, profileStoreFor } from './fakes/following';
import { DeferredMovieDetails } from './fakes/movie-details';
import { DeferredTimeline } from './fakes/timeline';

export async function renderTimeline() {
  const sessions = new FakeSessions();
  const repository = new DeferredTimeline();
  const store = new TimelineStore(new ListTimeline(repository), sessions);
  const profile = new DeferredFollowing();
  const profileStore = profileStoreFor(profile, sessions);
  const details = new DeferredMovieDetails();
  const ports = { getMovieDetails: new GetMovieDetails(details) };
  const wrapper = ({ children }: PropsWithChildren) =>
    <ProfileContext.Provider value={profileStore}><MovieDetailsContext.Provider value={ports}>
      <TimelineProvider store={store} sessions={sessions}>{children}</TimelineProvider>
    </MovieDetailsContext.Provider></ProfileContext.Provider>;
  const view = await render(<TimelineScreen />, { wrapper });
  return { store, sessions, repository, view, profile, profileStore, details };
}

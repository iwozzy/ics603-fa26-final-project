import { SearchMovies } from '../application/use-cases/search-movies';
import { HttpMovieSearchRepository } from '../adapters/outbound/api/movie-search-repository';
import { TimelineStore } from '../application/timeline-store';
import { ListTimeline } from '../application/use-cases/list-timeline';
import { HttpTimelineRepository } from '../adapters/outbound/api/timeline-repository';
import { ProfileStore } from '../application/profile-store';
import { FollowPerson } from '../application/use-cases/follow-person';
import { UnfollowPerson } from '../application/use-cases/unfollow-person';
import { GetProfile } from '../application/use-cases/get-profile';
import { SaveMovie } from '../application/use-cases/save-movie';
import { RemoveMovie } from '../application/use-cases/remove-movie';
import { SetMovieSeen } from '../application/use-cases/set-movie-seen';
import { HttpProfileRepository } from '../adapters/outbound/api/profile-repository';
import { HttpWatchlistRepository } from '../adapters/outbound/api/watchlist-repository';
import { HttpFollowingRepository } from '../adapters/outbound/api/following-repository';
import { SearchPeople } from '../application/use-cases/search-people';
import { HttpGuestSessionRepository } from '../adapters/outbound/api/guest-session-repository';
import { HttpPeopleSearchRepository } from '../adapters/outbound/api/people-search-repository';
import { GetMovieDetails } from '../application/use-cases/get-movie-details';
import { HttpMovieDetailsRepository } from '../adapters/outbound/api/movie-details-repository';
export function createContainer(fetchImpl: typeof fetch) {
  const sessions = new HttpGuestSessionRepository(fetchImpl);
  const following = new HttpFollowingRepository(fetchImpl, sessions);
  const watchlist = new HttpWatchlistRepository(fetchImpl, sessions);
  const profileStore = new ProfileStore(new GetProfile(new HttpProfileRepository(fetchImpl, sessions)), new FollowPerson(following), new UnfollowPerson(following), new SaveMovie(watchlist), new RemoveMovie(watchlist), new SetMovieSeen(watchlist), sessions);
  const timelineStore = new TimelineStore(new ListTimeline(new HttpTimelineRepository(fetchImpl, sessions)), sessions);
  return { searchMovies: new SearchMovies(new HttpMovieSearchRepository(fetchImpl, sessions)), profileStore, timelineStore, sessions, getMovieDetails: new GetMovieDetails(new HttpMovieDetailsRepository(fetchImpl, sessions)), searchPeople: new SearchPeople(new HttpPeopleSearchRepository(fetchImpl, sessions)) };
}

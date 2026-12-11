import { ProfileStore } from '../../application/profile-store';
import { FollowPerson } from '../../application/use-cases/follow-person';
import { GetProfile } from '../../application/use-cases/get-profile';
import { RemoveMovie } from '../../application/use-cases/remove-movie';
import { SaveMovie } from '../../application/use-cases/save-movie';
import { SetMovieSeen } from '../../application/use-cases/set-movie-seen';
import { UnfollowPerson } from '../../application/use-cases/unfollow-person';
import type { FollowingRepository } from '../../application/ports/following-repository';
import type { GuestSessionRepository } from '../../application/ports/guest-session-repository';
import type { ProfileRepository } from '../../application/ports/profile-repository';
import type { WatchlistRepository } from '../../application/ports/watchlist-repository';
import type { FollowingSnapshot, PersonIdentity } from '../../domain/following';
import type { MovieSearchCandidate } from '../../domain/movie-search';
import type { PersonSummary } from '../../domain/people';
import type { ProfileSnapshot } from '../../domain/profile';
import type { MovieIdentity, StoredMovieRef, WatchlistMovie, WatchlistSnapshot, WatchlistTarget } from '../../domain/watchlist';
/** What a watchlist write was addressed by: either identity may be read. */
type RecordedTarget = Partial<MovieIdentity> & Partial<StoredMovieRef>;
export const person = (providerId = 4139): PersonSummary => ({ provider: 'tmdb', providerId, name: 'Person ' + providerId, knownForDepartment: null, profileImageUrl: null, knownFor: [] });
export const snapshot = (...ids: number[]): FollowingSnapshot => ({ people: ids.map(person), limit: 3 });
export const movie = (providerId = 122906, releaseDate: string | null = '2013-01-01'): MovieSearchCandidate => ({ provider: 'tmdb', providerId, title: 'Movie ' + providerId, releaseDate, posterImageUrl: null, overview: null });
/** Watchlist snapshot; a negative id means that movie is seen. */
export const watchlist = (...ids: number[]): WatchlistSnapshot => ({ movies: ids.map((id): WatchlistMovie => ({ ...movie(Math.abs(id)), seen: id < 0 })), limit: 10 });
export const profile = (following: FollowingSnapshot = snapshot(), saved: WatchlistSnapshot = watchlist()): ProfileSnapshot => ({ following, watchlist: saved });
interface Deferred<T> { signal: AbortSignal; resolve(value: T): void; reject(error: Error): void; }
/** Deferred profile, following and watchlist repositories in one fake. */
export class DeferredFollowing implements FollowingRepository, ProfileRepository, WatchlistRepository {
  readonly unfollowCalls: { identity: PersonIdentity; signal: AbortSignal; resolve(): void; reject(error: Error): void }[] = [];
  unfollow(identity: PersonIdentity, signal: AbortSignal): Promise<void> { return new Promise((resolve, reject) => this.unfollowCalls.push({ identity, signal, resolve, reject })); }
  /** Resolving with a following snapshot stands for a profile with an empty watchlist. */
  readonly profileCalls: Deferred<ProfileSnapshot | FollowingSnapshot>[] = [];
  readonly followCalls: (Deferred<FollowingSnapshot> & { identity: PersonIdentity })[] = [];
  readonly saveCalls: (Deferred<WatchlistSnapshot> & { identity: RecordedTarget; seen: boolean })[] = [];
  get(signal: AbortSignal): Promise<ProfileSnapshot> {
    return new Promise((resolve, reject) => this.profileCalls.push({ signal, resolve: value => resolve('people' in value ? profile(value) : value), reject }));
  }
  follow(identity: PersonIdentity, signal: AbortSignal): Promise<FollowingSnapshot> { return new Promise((resolve, reject) => this.followCalls.push({ identity, signal, resolve, reject })); }
  save(identity: WatchlistTarget, seen: boolean, signal: AbortSignal): Promise<WatchlistSnapshot> { return new Promise((resolve, reject) => this.saveCalls.push({ identity, seen, signal, resolve, reject })); }
  readonly removeCalls: { identity: RecordedTarget; signal: AbortSignal; resolve(): void; reject(error: Error): void }[] = [];
  readonly setSeenCalls: { identity: RecordedTarget; seen: boolean; signal: AbortSignal; resolve(): void; reject(error: Error): void }[] = [];
  remove(identity: WatchlistTarget, signal: AbortSignal): Promise<void> { return new Promise((resolve, reject) => this.removeCalls.push({ identity, signal, resolve, reject })); }
  setSeen(identity: WatchlistTarget, seen: boolean, signal: AbortSignal): Promise<void> { return new Promise((resolve, reject) => this.setSeenCalls.push({ identity, seen, signal, resolve, reject })); }
}
export class FakeSessions implements GuestSessionRepository {
  identityGeneration = 0;
  private readonly listeners = new Set<(generation: number) => void>();
  ensureImpl: (signal: AbortSignal) => Promise<void> = async () => {};
  ensure(signal: AbortSignal): Promise<void> { return this.ensureImpl(signal); }
  invalidate(): void {}
  subscribeIdentityCreated(listener: (generation: number) => void): () => void { this.listeners.add(listener); return () => { this.listeners.delete(listener); }; }
  createGuest(): void { this.identityGeneration++; for (const listener of this.listeners) listener(this.identityGeneration); }
}
/** A profile store whose every port is backed by one fake repository. */
export function profileStoreFor(fake: FollowingRepository & ProfileRepository & WatchlistRepository, sessions: GuestSessionRepository = new FakeSessions()): ProfileStore {
  return new ProfileStore(new GetProfile(fake), new FollowPerson(fake), new UnfollowPerson(fake), new SaveMovie(fake),
    new RemoveMovie(fake), new SetMovieSeen(fake), sessions);
}

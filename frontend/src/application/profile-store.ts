import { personKey, type FollowingSnapshot } from '../domain/following';
import type { PersonSummary } from '../domain/people';
import { compareWatchlistMovies, sameWatchlistMovie, watchlistRowKey, type SaveableMovie, type WatchlistMovie, type WatchlistSnapshot, type WatchlistTarget } from '../domain/watchlist';
import type { GuestSessionRepository } from './ports/guest-session-repository';
import type { FollowPerson } from './use-cases/follow-person';
import type { GetProfile } from './use-cases/get-profile';
import type { RemoveMovie } from './use-cases/remove-movie';
import type { SaveMovie } from './use-cases/save-movie';
import type { SetMovieSeen } from './use-cases/set-movie-seen';
import type { UnfollowPerson } from './use-cases/unfollow-person';

type Phase = 'idle' | 'loading' | 'ready' | 'failed';
interface FollowingIntent { readonly id: number; readonly kind: 'follow' | 'unfollow'; readonly person: PersonSummary; }
type WatchlistIntent =
  | { readonly id: number; readonly kind: 'save'; readonly movie: SaveableMovie; readonly seen: boolean }
  | { readonly id: number; readonly kind: 'remove'; readonly movie: WatchlistTarget }
  | { readonly id: number; readonly kind: 'setSeen'; readonly movie: WatchlistTarget; readonly seen: boolean };

export interface FollowingViewState {
  readonly confirmed: FollowingSnapshot | null;
  readonly pending: readonly PersonSummary[];
  readonly people: readonly PersonSummary[];
  readonly phase: Phase;
  readonly canFollow: boolean;
}
export interface WatchlistViewState {
  readonly confirmed: WatchlistSnapshot | null;
  readonly pending: readonly WatchlistMovie[];
  readonly movies: readonly WatchlistMovie[];
  readonly phase: Phase;
  readonly canSave: boolean;
}
export interface ProfileViewState { readonly following: FollowingViewState; readonly watchlist: WatchlistViewState; }
export const initialProfileState: ProfileViewState = {
  following: { confirmed: null, pending: [], people: [], phase: 'idle', canFollow: false },
  watchlist: { confirmed: null, pending: [], movies: [], phase: 'idle', canSave: false },
};

/** One list's confirmed data, load phase, staleness revision and serial intent queue. */
interface Lane<S, I> {
  confirmed: S | null;
  phase: Phase;
  revision: number;
  intents: I[];
  sending?: { controller: AbortController };
}

export class ProfileStore {
  private state = initialProfileState;
  private readonly listeners = new Set<() => void>();
  private active = false;
  private epoch = 0;
  private identityGeneration: number;
  private unsubscribeIdentity?: () => void;
  private reading?: { controller: AbortController; promise: Promise<void>; following: number; watchlist: number };
  private readonly following: Lane<FollowingSnapshot, FollowingIntent> = { confirmed: null, phase: 'idle', revision: 0, intents: [] };
  private readonly watchlist: Lane<WatchlistSnapshot, WatchlistIntent> = { confirmed: null, phase: 'idle', revision: 0, intents: [] };
  private nextIntentId = 0;
  constructor(private readonly getProfile: GetProfile, private readonly follow: FollowPerson, private readonly unfollow: UnfollowPerson, private readonly save: SaveMovie, private readonly removeMovie: RemoveMovie, private readonly setMovieSeen: SetMovieSeen, private readonly sessions: GuestSessionRepository) { this.identityGeneration = sessions.identityGeneration; }
  getSnapshot = (): ProfileViewState => this.state;
  subscribe = (listener: () => void): (() => void) => { this.listeners.add(listener); return () => { this.listeners.delete(listener); }; };

  start(): void {
    if (this.active) return;
    if (this.identityGeneration !== this.sessions.identityGeneration) {
      this.identityGeneration = this.sessions.identityGeneration;
      this.forget();
    }
    this.active = true;
    this.unsubscribeIdentity = this.sessions.subscribeIdentityCreated(generation => {
      this.identityGeneration = generation;
      this.forget();
      void this.refresh();
    });
    void this.refresh();
  }
  stop(): void {
    this.active = false;
    this.unsubscribeIdentity?.(); this.unsubscribeIdentity = undefined;
    this.abandon();
    for (const lane of this.lanes()) lane.phase = lane.confirmed ? 'ready' : 'idle';
    this.publish();
  }
  private lanes(): Lane<unknown, unknown>[] { return [this.following, this.watchlist]; }
  /** Guest change: abandon all work and all data of both lists. */
  private forget(): void {
    this.abandon();
    for (const lane of this.lanes()) { lane.confirmed = null; lane.phase = 'idle'; }
    this.publish();
  }
  private abandon(): void {
    this.epoch++;
    this.reading?.controller.abort(); this.reading = undefined;
    for (const lane of this.lanes()) {
      lane.revision++;
      lane.sending?.controller.abort(); lane.sending = undefined;
      lane.intents = [];
    }
  }
  refresh = (): Promise<void> => {
    if (!this.active) return Promise.resolve();
    const following = this.following.revision, watchlist = this.watchlist.revision;
    if (this.reading?.following === following && this.reading.watchlist === watchlist) return this.reading.promise;
    this.reading?.controller.abort();
    this.reading = undefined;
    const epoch = this.epoch;
    const generation = this.sessions.identityGeneration;
    const controller = new AbortController();
    this.following.phase = 'loading'; this.watchlist.phase = 'loading';
    this.publish();
    const current = () => this.active && !controller.signal.aborted && this.epoch === epoch && this.sessions.identityGeneration === generation;
    // A list mutated since the read began keeps its own newer state.
    const unchanged = (lane: Lane<unknown, unknown>, revision: number) => lane.revision === revision;
    const promise = this.getProfile.execute(controller.signal).then(profile => {
      if (!current()) return;
      if (unchanged(this.following, following)) { this.following.confirmed = profile.following; this.following.phase = 'ready'; }
      if (unchanged(this.watchlist, watchlist)) { this.watchlist.confirmed = profile.watchlist; this.watchlist.phase = 'ready'; }
      this.publish();
    }, () => {
      if (!current()) return;
      if (unchanged(this.following, following)) this.following.phase = 'failed';
      if (unchanged(this.watchlist, watchlist)) this.watchlist.phase = 'failed';
      this.publish();
    }).finally(() => {
      if (this.reading?.controller !== controller) return;
      this.reading = undefined;
      if (!current()) return;
      // An obsolete read must settle loading without changing confirmed data.
      let changed = false;
      for (const lane of this.lanes()) {
        if (lane.phase === 'loading') { lane.phase = lane.confirmed ? 'ready' : 'failed'; changed = true; }
      }
      if (changed) this.publish();
    });
    this.reading = { controller, promise, following, watchlist };
    return promise;
  };
  requestFollow = (person: PersonSummary): boolean => {
    const view = this.state.following;
    if (!this.active || !view.canFollow || view.people.some(p => personKey(p) === personKey(person))) return false;
    return this.accept(this.following, { id: this.nextIntentId++, kind: 'follow', person }, this.drainFollowing);
  };
  requestUnfollow = (person: PersonSummary): boolean => {
    const view = this.state.following;
    if (!this.active || !view.confirmed || !view.people.some(p => personKey(p) === personKey(person))) return false;
    return this.accept(this.following, { id: this.nextIntentId++, kind: 'unfollow', person }, this.drainFollowing);
  };
  requestSave = (movie: SaveableMovie, seen: boolean): boolean => {
    const view = this.state.watchlist;
    if (!this.active || !view.confirmed) return false;
    const existing = view.movies.find(m => sameWatchlistMovie(m, movie));
    // Seen implies saved; neither action can be undone, so repeats are no-ops.
    if (existing ? !seen || existing.seen : !view.canSave) return false;
    return this.accept(this.watchlist, { id: this.nextIntentId++, kind: 'save', movie, seen }, this.drainWatchlist);
  };
  requestRemove = (movie: WatchlistTarget): boolean => {
    const view = this.state.watchlist;
    if (!this.active || !view.confirmed || !view.movies.some(m => sameWatchlistMovie(m, movie))) return false;
    return this.accept(this.watchlist, { id: this.nextIntentId++, kind: 'remove', movie }, this.drainWatchlist);
  };
  requestSetSeen = (movie: WatchlistTarget, seen: boolean): boolean => {
    const view = this.state.watchlist;
    const existing = view.movies.find(m => sameWatchlistMovie(m, movie));
    if (!this.active || !view.confirmed || !existing || existing.seen === seen) return false;
    return this.accept(this.watchlist, { id: this.nextIntentId++, kind: 'setSeen', movie, seen }, this.drainWatchlist);
  };
  private accept<S, I>(lane: Lane<S, I>, intent: I, drain: () => Promise<void>): boolean {
    lane.revision++;
    lane.intents.push(intent);
    this.publish();
    void drain();
    return true;
  }
  private drainFollowing = (): Promise<void> => this.drain(this.following, this.drainFollowing, (intent, signal) => {
    if (intent.kind === 'follow') return this.follow.execute(intent.person, signal);
    return this.unfollow.execute(intent.person, signal).then(() => {
      const previous = this.following.confirmed;
      return previous && { ...previous, people: previous.people.filter(p => personKey(p) !== personKey(intent.person)) };
    });
  });
  private drainWatchlist = (): Promise<void> => this.drain(this.watchlist, this.drainWatchlist, (intent, signal) => {
    if (intent.kind === 'save') return this.save.execute(intent.movie, intent.seen, signal);
    const target = intent.movie;
    // Empty 204s: apply the change to whatever is confirmed when the request settles.
    if (intent.kind === 'remove') return this.removeMovie.execute(target, signal).then(() => {
      const previous = this.watchlist.confirmed;
      return previous && { ...previous, movies: previous.movies.filter(m => !sameWatchlistMovie(m, target)) };
    });
    return this.setMovieSeen.execute(target, intent.seen, signal).then(() => {
      const previous = this.watchlist.confirmed;
      return previous && { ...previous, movies: previous.movies.map(m => sameWatchlistMovie(m, target) ? { ...m, seen: intent.seen } : m) };
    });
  });
  private async drain<S, I extends { readonly id: number }>(lane: Lane<S, I>, again: () => Promise<void>, send: (intent: I, signal: AbortSignal) => Promise<S | null>): Promise<void> {
    if (!this.active || lane.sending || !lane.intents.length) return;
    const intent = lane.intents[0];
    const epoch = this.epoch, generation = this.sessions.identityGeneration;
    const controller = new AbortController();
    const sending = { controller };
    lane.sending = sending;
    const current = () => this.active && this.epoch === epoch && this.sessions.identityGeneration === generation && !controller.signal.aborted;
    try {
      await this.sessions.ensure(controller.signal);
      if (!current()) return;
      const confirmed = await send(intent, controller.signal);
      if (current()) this.settle(lane, intent.id, confirmed);
    } catch {
      if (current()) this.settle(lane, intent.id, lane.confirmed);
    } finally {
      if (lane.sending === sending) { lane.sending = undefined; void again(); }
    }
  }
  /** Settles one list only; the other list's data and phase are untouched. */
  private settle<S, I extends { readonly id: number }>(lane: Lane<S, I>, id: number, confirmed: S | null): void {
    lane.revision++;
    lane.intents = lane.intents.filter(intent => intent.id !== id);
    lane.confirmed = confirmed;
    lane.phase = confirmed ? 'ready' : 'failed';
    this.publish();
  }
  private publish(): void {
    this.state = { following: this.followingView(), watchlist: this.watchlistView() };
    for (const listener of this.listeners) listener();
  }
  private followingView(): FollowingViewState {
    const { confirmed, phase, intents } = this.following;
    let people = [...(confirmed?.people ?? [])];
    const additions = new Map<string, PersonSummary>();
    for (const intent of intents) {
      const key = personKey(intent.person);
      if (intent.kind === 'unfollow') {
        people = people.filter(p => personKey(p) !== key);
        additions.delete(key);
      } else {
        if (!people.some(p => personKey(p) === key)) people.unshift(intent.person);
        additions.set(key, intent.person);
      }
    }
    return { confirmed, pending: [...additions.values()], people, phase, canFollow: confirmed !== null && people.length < confirmed.limit };
  }
  private watchlistView(): WatchlistViewState {
    const { confirmed, phase, intents } = this.watchlist;
    let movies = [...(confirmed?.movies ?? [])];
    const pending = new Map<string, WatchlistMovie>();
    // Pending entries are keyed by the row key of the movies entry they show,
    // so an id-only save that merged with a confirmed entry is listed once.
    for (const intent of intents) {
      const index = movies.findIndex(m => sameWatchlistMovie(m, intent.movie));
      if (intent.kind === 'remove') {
        movies = movies.filter(m => !sameWatchlistMovie(m, intent.movie));
        for (const [key, entry] of pending) if (sameWatchlistMovie(entry, intent.movie)) pending.delete(key);
      } else if (intent.kind === 'setSeen') {
        if (index < 0) continue;
        const key = watchlistRowKey(movies[index]);
        movies[index] = { ...movies[index], seen: intent.seen };
        if (pending.has(key)) pending.set(key, movies[index]);
      } else {
        if (index < 0) movies.push({ ...intent.movie, seen: intent.seen });
        else movies[index] = { ...movies[index], seen: movies[index].seen || intent.seen };
        const entry = movies[index < 0 ? movies.length - 1 : index];
        pending.set(watchlistRowKey(entry), entry);
      }
    }
    // Same order as the server, so pending saves land where they will stay.
    movies.sort(compareWatchlistMovies);
    return { confirmed, pending: [...pending.values()], movies, phase, canSave: confirmed !== null && movies.length < confirmed.limit };
  }
}

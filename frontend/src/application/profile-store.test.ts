import type { WatchlistMovie, WatchlistSnapshot } from '../domain/watchlist';
import { DeferredFollowing, FakeSessions, movie, person, profile, profileStoreFor, snapshot, watchlist } from '../test-utils/fakes/following';
const flushPromises = async () => { for (let i = 0; i < 20; i++) await Promise.resolve(); };
function harness() {
  const fake = new DeferredFollowing();
  const sessions = new FakeSessions();
  const store = profileStoreFor(fake, sessions);
  return { fake, sessions, store };
}
async function ready(...ids: number[]) {
  const h = harness(); h.store.start(); h.fake.profileCalls[0].resolve(snapshot(...ids)); await flushPromises(); return h;
}

test('construction performs no I/O and unknown/inactive state rejects follows', () => {
  const { store, fake } = harness();
  expect(fake.profileCalls).toHaveLength(0);
  expect(store.requestFollow(person())).toBe(false);
  expect(store.getSnapshot().following).toBe(store.getSnapshot().following);
  store.start();
  expect(store.getSnapshot().following.canFollow).toBe(false);
  expect(store.requestFollow(person())).toBe(false);
  store.stop();
});

test('pending_third_hides_actions_and_rejection_releases_slot', async () => {
  const { store, fake } = await ready(1, 2);
  expect(store.requestFollow(person(3))).toBe(true);
  expect(store.getSnapshot().following.canFollow).toBe(false);
  expect(store.requestFollow(person(4))).toBe(false);
  await flushPromises(); fake.followCalls[0].reject(new Error('cap')); await flushPromises();
  expect(store.getSnapshot().following.canFollow).toBe(true);
  expect(store.getSnapshot().following.people.map(p => p.providerId)).toEqual([1, 2]);
  expect(fake.profileCalls).toHaveLength(1);
  store.stop();
});

test('duplicate_identity_has_one_pending_entry', async () => {
  const { store, fake } = await ready();
  expect(store.requestFollow(person(1))).toBe(true);
  expect(store.requestFollow({ ...person(1), name: 'Duplicate' })).toBe(false);
  expect(store.getSnapshot().following.pending).toHaveLength(1);
  await flushPromises(); expect(fake.followCalls).toHaveLength(1); store.stop();
});

test('mutations_send_sequentially_and_preserve_other_pending_entries', async () => {
  const { store, fake } = await ready();
  for (const i of [1, 2, 3]) expect(store.requestFollow(person(i))).toBe(true);
  expect(store.getSnapshot().following.people.map(p => p.providerId)).toEqual([3, 2, 1]);
  await flushPromises(); expect(fake.followCalls).toHaveLength(1);
  fake.followCalls[0].resolve(snapshot(1)); await flushPromises();
  expect(store.getSnapshot().following.people.map(p => p.providerId)).toEqual([3, 2, 1]);
  expect(fake.followCalls).toHaveLength(2);
  fake.followCalls[1].reject(new Error('failed')); await flushPromises();
  expect(store.getSnapshot().following.people.map(p => p.providerId)).toEqual([3, 1]);
  expect(fake.followCalls).toHaveLength(3);
  fake.followCalls[2].resolve(snapshot(3, 1)); await flushPromises();
  expect(store.getSnapshot().following.pending).toHaveLength(0);
  expect(store.getSnapshot().following.people.map(p => p.providerId)).toEqual([3, 1]); store.stop();
});

test('old_read_cannot_replace_newer_mutation_snapshot', async () => {
  const { store, fake } = await ready();
  const read = store.refresh();
  store.requestFollow(person(1)); await flushPromises();
  fake.followCalls[0].resolve(snapshot(1)); await flushPromises();
  fake.profileCalls[1].resolve(snapshot()); await read;
  expect(store.getSnapshot().following.people.map(p => p.providerId)).toEqual([1]); store.stop();
});

test('initial_failure_is_unknown_but_refresh_failure_preserves_confirmed', async () => {
  const { store, fake } = harness(); store.start();
  fake.profileCalls[0].reject(new Error('offline')); await flushPromises();
  expect(store.getSnapshot().following).toMatchObject({ phase: 'failed', confirmed: null, canFollow: false, people: [] });
  const retry = store.refresh(); fake.profileCalls[1].resolve(snapshot(1)); await retry;
  const refresh = store.refresh(); fake.profileCalls[2].reject(new Error('offline')); await refresh;
  expect(store.getSnapshot().following.people.map(p => p.providerId)).toEqual([1]);
  expect(store.getSnapshot().following.canFollow).toBe(true); store.stop();
});

test('lost_response_rolls_back_without_get_then_manual_retry_succeeds', async () => {
  const { store, fake } = await ready(1, 2);
  const readsBeforeFailure = fake.profileCalls.length;
  store.requestFollow(person(3)); await flushPromises();
  fake.followCalls[0].reject(new Error('lost response')); await flushPromises();
  expect(store.getSnapshot().following.pending).toHaveLength(0);
  expect(fake.profileCalls).toHaveLength(readsBeforeFailure);
  expect(store.requestFollow(person(3))).toBe(true); await flushPromises();
  fake.followCalls[1].resolve(snapshot(3, 2, 1)); await flushPromises();
  expect(store.getSnapshot().following.people.map(p => p.providerId)).toEqual([3, 2, 1]); store.stop();
});

test('navigation_subscribers_do_not_own_mutation_lifetime', async () => {
  const { store, fake } = await ready();
  const unsubscribe = store.subscribe(() => {});
  store.requestFollow(person()); await flushPromises(); unsubscribe();
  expect(fake.followCalls[0].signal.aborted).toBe(false);
  fake.followCalls[0].resolve(snapshot(4139)); await flushPromises();
  expect(store.getSnapshot().following.people).toHaveLength(1); store.stop();
});

test('new guest discards queue and ignores old mutation and read responses', async () => {
  const { store, fake, sessions } = await ready();
  const oldRead = store.refresh();
  store.requestFollow(person(1)); store.requestFollow(person(2)); await flushPromises();
  sessions.createGuest();
  expect(fake.followCalls[0].signal.aborted).toBe(true);
  expect(store.getSnapshot().following).toMatchObject({ confirmed: null, pending: [], canFollow: false });
  fake.followCalls[0].resolve(snapshot(1)); fake.profileCalls[1].resolve(snapshot(1)); await oldRead; await flushPromises();
  expect(fake.followCalls).toHaveLength(1);
  expect(fake.profileCalls).toHaveLength(3);
  fake.profileCalls[2].resolve(snapshot()); await flushPromises();
  expect(store.getSnapshot().following.people).toEqual([]); store.stop();
});

test('new guest during queued readiness prevents dispatch and loads once', async () => {
  const { store, fake, sessions } = await ready(1);
  let finish!: () => void;
  sessions.ensureImpl = () => new Promise<void>(resolve => { finish = resolve; });
  store.requestFollow(person(2)); store.requestFollow(person(3)); await flushPromises();
  sessions.createGuest(); finish(); await flushPromises();
  expect(fake.followCalls).toHaveLength(0);
  expect(fake.profileCalls).toHaveLength(2);
  fake.profileCalls[1].resolve(snapshot()); await flushPromises();
  expect(store.getSnapshot().following.people).toEqual([]); store.stop();
});

test('initial guest notification restarts read exactly once and readiness invalidation preserves data', async () => {
  const { store, fake, sessions } = harness(); store.start(); sessions.createGuest();
  fake.profileCalls[0].resolve(snapshot(99)); fake.profileCalls[1].resolve(snapshot(1)); await flushPromises();
  expect(fake.profileCalls).toHaveLength(2);
  sessions.invalidate();
  expect(store.getSnapshot().following.people.map(p => p.providerId)).toEqual([1]); store.stop();
});

test('deduplicated reads and start stop start ignore abandoned work', async () => {
  const { store, fake } = harness(); store.start(); store.start();
  const one = store.refresh(), two = store.refresh();
  expect(fake.profileCalls).toHaveLength(1); store.stop();
  expect(fake.profileCalls[0].signal.aborted).toBe(true);
  store.start(); fake.profileCalls[0].resolve(snapshot(99)); await Promise.all([one, two]);
  expect(store.getSnapshot().following.people).toEqual([]);
  fake.profileCalls[1].resolve(snapshot(1)); await flushPromises();
  expect(store.getSnapshot().following.people.map(p => p.providerId)).toEqual([1]); store.stop();
});

test('restart after a missed guest creation clears old follows before allowing actions', async () => {
  const { store, fake, sessions } = await ready(1);
  store.stop(); sessions.createGuest(); store.start();
  expect(store.getSnapshot().following).toMatchObject({ confirmed: null, people: [], pending: [], canFollow: false, phase: 'loading' });
  expect(store.requestFollow(person(2))).toBe(false);
  await flushPromises(); expect(fake.followCalls).toHaveLength(0);
  fake.profileCalls[1].resolve(snapshot()); await flushPromises();
  expect(store.getSnapshot().following.canFollow).toBe(true);
  store.stop();
});

test('ordinary refresh supersedes a read made obsolete by a failed mutation without failure-triggered GET', async () => {
  const { store, fake } = await ready(1, 2);
  const obsolete = store.refresh();
  store.requestFollow(person(3)); await flushPromises();
  fake.followCalls[0].reject(new Error('lost response after commit')); await flushPromises();
  expect(fake.profileCalls).toHaveLength(2);
  const navigation = store.refresh();
  expect(fake.profileCalls).toHaveLength(3);
  expect(fake.profileCalls[1].signal.aborted).toBe(true);
  fake.profileCalls[2].resolve(snapshot(3, 2, 1)); await navigation;
  fake.profileCalls[1].resolve(snapshot(1, 2)); await obsolete;
  expect(store.getSnapshot().following.people.map(p => p.providerId)).toEqual([3, 2, 1]);
  store.stop();
});


test('unfollow_removes_immediately_and_204_confirms_without_get', async () => {
  const { store, fake } = await ready(3, 2, 1);
  expect(store.requestUnfollow(person(2))).toBe(true);
  expect(store.getSnapshot().following.people.map(p => p.providerId)).toEqual([3, 1]);
  expect(store.getSnapshot().following.canFollow).toBe(true);
  expect(store.requestUnfollow(person(2))).toBe(false);
  expect(store.requestUnfollow(person(99))).toBe(false);
  await flushPromises(); expect(fake.unfollowCalls).toHaveLength(1);
  fake.unfollowCalls[0].resolve(); await flushPromises();
  expect(store.getSnapshot().following.confirmed).toEqual(snapshot(3, 1));
  expect(fake.profileCalls).toHaveLength(1); store.stop();
});

test('unfollow_failure_restores_original_order_and_manual_retry_is_safe', async () => {
  const { store, fake } = await ready(3, 2, 1);
  store.requestUnfollow(person(2)); await flushPromises();
  fake.unfollowCalls[0].reject(new Error('committed but lost')); await flushPromises();
  expect(store.getSnapshot().following.people.map(p => p.providerId)).toEqual([3, 2, 1]);
  expect(fake.profileCalls).toHaveLength(1); expect(fake.unfollowCalls).toHaveLength(1);
  expect(store.requestUnfollow(person(2))).toBe(true); await flushPromises();
  fake.unfollowCalls[1].resolve(); await flushPromises();
  expect(store.getSnapshot().following.people.map(p => p.providerId)).toEqual([3, 1]); store.stop();
});

test('mixed_intents_keep_click_order_for_same_identity', async () => {
  const { store, fake } = await ready(2);
  expect(store.requestFollow(person(1))).toBe(true);
  expect(store.requestUnfollow(person(1))).toBe(true);
  expect(store.requestFollow(person(1))).toBe(true);
  expect(store.getSnapshot().following.pending.map(p => p.providerId)).toEqual([1]);
  await flushPromises(); expect(fake.followCalls).toHaveLength(1); expect(fake.unfollowCalls).toHaveLength(0);
  fake.followCalls[0].resolve(snapshot(1, 2)); await flushPromises();
  expect(store.getSnapshot().following.people.map(p => p.providerId)).toEqual([1, 2]);
  expect(fake.unfollowCalls).toHaveLength(1); expect(fake.followCalls).toHaveLength(1);
  fake.unfollowCalls[0].resolve(); await flushPromises();
  expect(store.getSnapshot().following.people.map(p => p.providerId)).toEqual([1, 2]);
  expect(fake.followCalls).toHaveLength(2);
  fake.followCalls[1].resolve(snapshot(1, 2)); await flushPromises();
  expect(store.getSnapshot().following.pending).toEqual([]); store.stop();
});

test.each([true, false])('unfollow_pending_follow_does_not_resurrect_on_earlier_settlement %s', async succeeds => {
  const { store, fake } = await ready(2);
  store.requestFollow(person(1)); store.requestUnfollow(person(1));
  expect(store.getSnapshot().following.pending).toEqual([]);
  await flushPromises();
  if (succeeds) fake.followCalls[0].resolve(snapshot(1, 2)); else fake.followCalls[0].reject(new Error('failed follow'));
  await flushPromises();
  expect(store.getSnapshot().following.people.map(p => p.providerId)).toEqual([2]);
  expect(fake.unfollowCalls).toHaveLength(1);
  fake.unfollowCalls[0].resolve(); await flushPromises();
  expect(store.getSnapshot().following.confirmed).toEqual(snapshot(2)); store.stop();
});

test('failed_removal_at_cap_preserves_queued_replacement', async () => {
  const { store, fake } = await ready(3, 2, 1);
  store.requestUnfollow(person(2)); expect(store.requestFollow(person(4))).toBe(true);
  await flushPromises(); expect(fake.followCalls).toHaveLength(0);
  fake.unfollowCalls[0].reject(new Error('failed')); await flushPromises();
  expect(store.getSnapshot().following.people.map(p => p.providerId)).toEqual([4, 3, 2, 1]);
  expect(store.getSnapshot().following.canFollow).toBe(false); expect(store.requestFollow(person(5))).toBe(false);
  expect(fake.followCalls).toHaveLength(1);
  fake.followCalls[0].reject(new Error('server cap')); await flushPromises();
  expect(store.getSnapshot().following.people.map(p => p.providerId)).toEqual([3, 2, 1]); store.stop();
});

test('multiple_unfollows_settle_independently_and_restore_full_order', async () => {
  const { store, fake } = await ready(3, 2, 1);
  store.requestUnfollow(person(3)); store.requestUnfollow(person(1));
  expect(store.getSnapshot().following.people.map(p => p.providerId)).toEqual([2]);
  await flushPromises(); fake.unfollowCalls[0].reject(new Error('failed')); await flushPromises();
  expect(store.getSnapshot().following.people.map(p => p.providerId)).toEqual([3, 2]);
  fake.unfollowCalls[1].reject(new Error('failed')); await flushPromises();
  expect(store.getSnapshot().following.people.map(p => p.providerId)).toEqual([3, 2, 1]); store.stop();
});

test('unfollow_ignores_stale_read_and_survives_navigation_and_refresh_failure', async () => {
  const { store, fake } = await ready(3, 2, 1);
  const read = store.refresh(); const unsubscribe = store.subscribe(() => {});
  store.requestUnfollow(person(2)); await flushPromises(); unsubscribe();
  expect(fake.unfollowCalls[0].signal.aborted).toBe(false);
  fake.profileCalls[1].resolve(snapshot(3, 2, 1)); await read;
  expect(store.getSnapshot().following.people.map(p => p.providerId)).toEqual([3, 1]);
  const refresh = store.refresh(); fake.profileCalls[2].reject(new Error('offline')); await refresh;
  fake.unfollowCalls[0].resolve(); await flushPromises();
  expect(store.getSnapshot().following.people.map(p => p.providerId)).toEqual([3, 1]); store.stop();
});

test('new_guest_discards_active_and_queued_unfollows_and_late_responses', async () => {
  const { store, fake, sessions } = await ready(3, 2, 1);
  store.requestUnfollow(person(2)); store.requestUnfollow(person(3)); await flushPromises();
  sessions.createGuest(); expect(fake.unfollowCalls[0].signal.aborted).toBe(true);
  fake.unfollowCalls[0].resolve(); fake.profileCalls[1].resolve(snapshot(99)); await flushPromises();
  expect(fake.unfollowCalls).toHaveLength(1);
  expect(store.getSnapshot().following.people.map(p => p.providerId)).toEqual([99]); store.stop();
});

test('new_guest_during_unfollow_readiness_prevents_obsolete_dispatch', async () => {
  const { store, fake, sessions } = await ready(3, 2, 1);
  let finish!: () => void;
  sessions.ensureImpl = () => new Promise<void>(resolve => { finish = resolve; });
  store.requestUnfollow(person(2)); store.requestUnfollow(person(3)); await flushPromises();
  sessions.createGuest(); finish(); await flushPromises();
  expect(fake.unfollowCalls).toHaveLength(0); expect(fake.profileCalls).toHaveLength(2);
  fake.profileCalls[1].resolve(snapshot()); await flushPromises();
  expect(store.getSnapshot().following.people).toEqual([]); store.stop();
});

test('unfollow_rejects_unknown_or_inactive_and_stop_restart_abandons_old_delete', async () => {
  const h = harness(); expect(h.store.requestUnfollow(person(1))).toBe(false);
  h.store.start(); expect(h.store.requestUnfollow(person(1))).toBe(false); h.store.stop();
  const { store, fake } = await ready(1);
  store.requestUnfollow(person(1)); await flushPromises(); store.stop();
  expect(fake.unfollowCalls[0].signal.aborted).toBe(true);
  expect(store.requestUnfollow(person(1))).toBe(false); store.start();
  fake.unfollowCalls[0].resolve(); fake.profileCalls[1].resolve(snapshot(1)); await flushPromises();
  expect(store.getSnapshot().following.people.map(p => p.providerId)).toEqual([1]); store.stop();
});

async function readyProfile(value = profile()) {
  const h = harness(); h.store.start(); h.fake.profileCalls[0].resolve(value); await flushPromises(); return h;
}
const saved = (h: ReturnType<typeof harness>) => h.store.getSnapshot().watchlist.movies.map(m => [m.providerId, m.seen]);

test('watchlist is unknown until the profile read and rejects saves until then', async () => {
  const h = harness();
  expect(h.store.requestSave(movie(1), false)).toBe(false);
  h.store.start();
  expect(h.store.getSnapshot().watchlist).toMatchObject({ confirmed: null, phase: 'loading', canSave: false });
  expect(h.store.requestSave(movie(1), false)).toBe(false);
  h.fake.profileCalls[0].resolve(profile(snapshot(1), watchlist(-2, 3))); await flushPromises();
  expect(h.store.getSnapshot().watchlist).toMatchObject({ confirmed: watchlist(-2, 3), phase: 'ready', canSave: true, pending: [] });
  expect(h.store.getSnapshot().following.people.map(p => p.providerId)).toEqual([1]);
  expect(h.fake.profileCalls).toHaveLength(1);
  h.store.stop();
});

test('requestSave adds unseen and seen projections', async () => {
  const h = await readyProfile();
  expect(h.store.requestSave(movie(1), false)).toBe(true);
  expect(saved(h)).toEqual([[1, false]]);
  expect(h.store.requestSave(movie(2), true)).toBe(true);
  expect(saved(h)).toEqual([[1, false], [2, true]]);
  expect(h.store.getSnapshot().watchlist.pending.map(m => [m.providerId, m.seen])).toEqual([[1, false], [2, true]]);
  await flushPromises();
  expect(h.fake.saveCalls.map(c => [c.identity.providerId, c.seen])).toEqual([[1, false]]);
  h.fake.saveCalls[0].resolve(watchlist(1)); await flushPromises();
  expect(h.store.getSnapshot().watchlist.confirmed).toEqual(watchlist(1));
  expect(h.store.getSnapshot().watchlist.pending.map(m => m.providerId)).toEqual([2]);
  h.fake.saveCalls[1].resolve(watchlist(-2, 1)); await flushPromises();
  expect(h.store.getSnapshot().watchlist).toMatchObject({ confirmed: watchlist(-2, 1), pending: [] });
  expect(saved(h)).toEqual([[1, false], [2, true]]);
  h.store.stop();
});

test('requestSave rejects no-ops', async () => {
  const h = await readyProfile(profile(snapshot(), watchlist(1, -2)));
  expect(h.store.requestSave(movie(1), false)).toBe(false);
  expect(h.store.requestSave(movie(2), true)).toBe(false);
  expect(h.store.requestSave(movie(2), false)).toBe(false);
  expect(h.store.requestSave(movie(3), false)).toBe(true);
  expect(h.store.requestSave(movie(3), false)).toBe(false);
  expect(h.store.requestSave(movie(4), true)).toBe(true);
  expect(h.store.requestSave(movie(4), true)).toBe(false);
  expect(h.store.requestSave(movie(4), false)).toBe(false);
  await flushPromises();
  expect(h.fake.saveCalls).toHaveLength(1);
  h.store.stop();
});

test('seen after pending add survives add failure', async () => {
  const h = await readyProfile();
  expect(h.store.requestSave(movie(1), false)).toBe(true);
  expect(h.store.requestSave(movie(1), true)).toBe(true);
  expect(saved(h)).toEqual([[1, true]]);
  await flushPromises();
  h.fake.saveCalls[0].reject(new Error('add failed')); await flushPromises();
  expect(saved(h)).toEqual([[1, true]]);
  expect(h.fake.saveCalls.map(c => c.seen)).toEqual([false, true]);
  h.fake.saveCalls[1].resolve(watchlist(-1)); await flushPromises();
  expect(h.store.getSnapshot().watchlist).toMatchObject({ confirmed: watchlist(-1), pending: [] });
  h.store.stop();
});

test('add success then seen failure keeps the movie added and unseen', async () => {
  const h = await readyProfile();
  h.store.requestSave(movie(1), false); h.store.requestSave(movie(1), true); await flushPromises();
  h.fake.saveCalls[0].resolve(watchlist(1)); await flushPromises();
  expect(saved(h)).toEqual([[1, true]]);
  h.fake.saveCalls[1].reject(new Error('seen failed')); await flushPromises();
  expect(saved(h)).toEqual([[1, false]]);
  h.store.stop();
});

test('seen failure after confirmed add restores only Seen?', async () => {
  const h = await readyProfile(profile(snapshot(), watchlist(2, 1)));
  expect(h.store.requestSave(movie(1), true)).toBe(true);
  expect(saved(h)).toEqual([[1, true], [2, false]]);
  await flushPromises(); h.fake.saveCalls[0].reject(new Error('failed')); await flushPromises();
  expect(saved(h)).toEqual([[1, false], [2, false]]);
  h.store.stop();
});

test('seen failure on an unsaved movie restores both actions', async () => {
  const h = await readyProfile();
  h.store.requestSave(movie(1), true); await flushPromises();
  h.fake.saveCalls[0].reject(new Error('failed')); await flushPromises();
  expect(saved(h)).toEqual([]);
  expect(h.store.getSnapshot().watchlist.pending).toEqual([]);
  h.store.stop();
});

test('canSave false at ten projected movies; seen still accepted on a saved unseen movie', async () => {
  const h = await readyProfile(profile(snapshot(), watchlist(1, 2, 3, 4, 5, 6, 7, 8, 9)));
  expect(h.store.getSnapshot().watchlist.canSave).toBe(true);
  expect(h.store.requestSave(movie(10), false)).toBe(true);
  expect(h.store.getSnapshot().watchlist.canSave).toBe(false);
  expect(h.store.requestSave(movie(11), false)).toBe(false);
  expect(h.store.requestSave(movie(11), true)).toBe(false);
  expect(h.store.requestSave(movie(4), true)).toBe(true);
  expect(h.store.requestSave(movie(10), true)).toBe(true);
  expect(h.store.getSnapshot().watchlist.movies).toHaveLength(10);
  await flushPromises(); h.fake.saveCalls[0].reject(new Error('cap')); await flushPromises();
  expect(h.store.getSnapshot().watchlist.movies).toHaveLength(10);
  expect(h.store.getSnapshot().watchlist.canSave).toBe(false);
  h.store.stop();
});

test('queues are independent', async () => {
  const h = await readyProfile();
  h.store.requestFollow(person(1)); await flushPromises();
  expect(h.fake.followCalls).toHaveLength(1);
  h.store.requestSave(movie(1), false); await flushPromises();
  expect(h.fake.saveCalls).toHaveLength(1);
  h.store.requestSave(movie(2), false); h.fake.saveCalls[0].resolve(watchlist(1)); await flushPromises();
  expect(h.fake.saveCalls).toHaveLength(2);
  h.store.requestFollow(person(2)); h.fake.followCalls[0].resolve(snapshot(1)); await flushPromises();
  expect(h.fake.followCalls).toHaveLength(2);
  expect(h.fake.saveCalls[1].signal.aborted).toBe(false);
  h.store.stop();
});

test('profile read adopts only lists unchanged since it began', async () => {
  const h = await readyProfile(profile(snapshot(1), watchlist(9)));
  const read = h.store.refresh();
  expect(h.store.getSnapshot().following.phase).toBe('loading');
  h.store.requestSave(movie(1), true); await flushPromises();
  h.fake.profileCalls[1].resolve(profile(snapshot(2, 1), watchlist(9, 8))); await read; await flushPromises();
  expect(h.store.getSnapshot().following).toMatchObject({ phase: 'ready', confirmed: snapshot(2, 1) });
  expect(h.store.getSnapshot().watchlist.confirmed).toEqual(watchlist(9));
  expect(saved(h)).toEqual([[1, true], [9, false]]);
  expect(h.store.getSnapshot().watchlist.phase).toBe('ready');
  const following = h.store.getSnapshot().following;
  h.fake.saveCalls[0].resolve(watchlist(-1, 9)); await flushPromises();
  expect(h.store.getSnapshot().following).toEqual(following);
  expect(h.store.getSnapshot().watchlist.confirmed).toEqual(watchlist(-1, 9));
  h.store.stop();
});

test('a save settling during a read does not mark following ready', async () => {
  const h = await readyProfile();
  h.store.requestSave(movie(1), false); await flushPromises();
  const read = h.store.refresh();
  expect(h.store.getSnapshot().following.phase).toBe('loading');
  h.fake.saveCalls[0].resolve(watchlist(1)); await flushPromises();
  expect(h.store.getSnapshot().following.phase).toBe('loading');
  h.fake.profileCalls[1].reject(new Error('offline')); await read; await flushPromises();
  expect(h.store.getSnapshot().following.phase).toBe('failed');
  expect(h.store.getSnapshot().watchlist).toMatchObject({ phase: 'ready', confirmed: watchlist(1) });
  h.store.stop();
});

test('a follow during a read keeps the read from replacing following but adopts its watchlist', async () => {
  const h = await readyProfile();
  const read = h.store.refresh();
  h.store.requestFollow(person(1)); await flushPromises();
  h.fake.profileCalls[1].resolve(profile(snapshot(), watchlist(5))); await read; await flushPromises();
  expect(h.store.getSnapshot().following.people.map(p => p.providerId)).toEqual([1]);
  expect(h.store.getSnapshot().watchlist).toMatchObject({ phase: 'ready', confirmed: watchlist(5) });
  h.store.stop();
});

test('follow POST updates only following; save POST updates only watchlist', async () => {
  const h = await readyProfile(profile(snapshot(), watchlist(7)));
  h.store.requestFollow(person(1)); await flushPromises();
  h.fake.followCalls[0].resolve(snapshot(1)); await flushPromises();
  expect(h.store.getSnapshot().watchlist.confirmed).toEqual(watchlist(7));
  h.store.requestSave(movie(1), false); await flushPromises();
  h.fake.saveCalls[0].resolve(watchlist(1, 7)); await flushPromises();
  expect(h.store.getSnapshot().following.confirmed).toEqual(snapshot(1));
  expect(h.store.getSnapshot().watchlist.confirmed).toEqual(watchlist(1, 7));
  h.store.stop();
});

test('new guest abandons both queues', async () => {
  const h = await readyProfile();
  h.store.requestSave(movie(1), false); h.store.requestSave(movie(2), true);
  h.store.requestFollow(person(1)); h.store.requestFollow(person(2)); await flushPromises();
  h.sessions.createGuest();
  expect(h.fake.saveCalls[0].signal.aborted).toBe(true);
  expect(h.fake.followCalls[0].signal.aborted).toBe(true);
  expect(h.store.getSnapshot().watchlist).toMatchObject({ confirmed: null, pending: [], movies: [], canSave: false });
  expect(h.store.getSnapshot().following).toMatchObject({ confirmed: null, pending: [], people: [], canFollow: false });
  h.fake.saveCalls[0].resolve(watchlist(1)); h.fake.followCalls[0].resolve(snapshot(1)); await flushPromises();
  expect(h.fake.saveCalls).toHaveLength(1);
  expect(h.fake.followCalls).toHaveLength(1);
  expect(h.fake.profileCalls).toHaveLength(2);
  expect(h.store.getSnapshot().watchlist.movies).toEqual([]);
  h.fake.profileCalls[1].resolve(profile()); await flushPromises();
  expect(h.store.getSnapshot().watchlist).toMatchObject({ confirmed: watchlist(), phase: 'ready', canSave: true });
  h.store.stop();
});

test('no reconciliation read after save failure', async () => {
  const h = await readyProfile();
  h.store.requestSave(movie(1), false); await flushPromises();
  h.fake.saveCalls[0].reject(new Error('lost')); await flushPromises();
  expect(h.fake.profileCalls).toHaveLength(1);
  expect(h.store.requestSave(movie(1), false)).toBe(true);
  h.store.stop();
});

test('pending movies use the search summary until the server returns its own', async () => {
  const h = await readyProfile();
  h.store.requestSave({ ...movie(1), title: 'Search title' }, false);
  expect(h.store.getSnapshot().watchlist.movies[0]).toMatchObject({ title: 'Search title', seen: false });
  await flushPromises(); h.fake.saveCalls[0].resolve(watchlist(1)); await flushPromises();
  expect(h.store.getSnapshot().watchlist.movies[0].title).toBe('Movie 1');
  h.store.stop();
});

/** Watchlist of [id, releaseDate, seen] entries, in the given order. */
const dated = (...entries: [number, string | null, boolean?][]): WatchlistSnapshot =>
  ({ movies: entries.map(([id, releaseDate, seen = false]) => ({ ...movie(id, releaseDate), seen })), limit: 10 });
const ids = (h: ReturnType<typeof harness>) => h.store.getSnapshot().watchlist.movies.map(m => m.providerId);

test('remove removes immediately and 204 confirms locally without a read', async () => {
  const h = await readyProfile(profile(snapshot(), watchlist(1, 2)));
  expect(h.store.requestRemove(movie(1))).toBe(true);
  expect(saved(h)).toEqual([[2, false]]);
  expect(h.store.requestRemove(movie(1))).toBe(false);
  expect(h.store.requestRemove(movie(3))).toBe(false);
  await flushPromises();
  expect(h.fake.removeCalls.map(c => c.identity.providerId)).toEqual([1]);
  h.fake.removeCalls[0].resolve(); await flushPromises();
  expect(h.store.getSnapshot().watchlist).toMatchObject({ confirmed: watchlist(2), phase: 'ready', canSave: true });
  expect(h.fake.profileCalls).toHaveLength(1);
  h.store.stop();
});

test('remove failure restores the movie in sorted position and keeps unrelated pending intents', async () => {
  const h = await readyProfile(profile(snapshot(), dated([1, '2020-01-01'], [2, '2015-01-01', true], [3, '2010-01-01'])));
  expect(h.store.requestRemove(movie(2))).toBe(true);
  expect(h.store.requestSetSeen(movie(3), true)).toBe(true);
  expect(saved(h)).toEqual([[1, false], [3, true]]);
  await flushPromises(); h.fake.removeCalls[0].reject(new Error('failed')); await flushPromises();
  expect(saved(h)).toEqual([[1, false], [2, true], [3, true]]);
  expect(h.fake.setSeenCalls.map(c => [c.identity.providerId, c.seen])).toEqual([[3, true]]);
  h.fake.setSeenCalls[0].resolve(); await flushPromises();
  expect(h.store.getSnapshot().watchlist.confirmed).toEqual(dated([1, '2020-01-01'], [2, '2015-01-01', true], [3, '2010-01-01', true]));
  expect(h.fake.profileCalls).toHaveLength(1);
  h.store.stop();
});

test('setSeen flips immediately, confirms locally, and rejects no-op targets', async () => {
  const h = await readyProfile(profile(snapshot(), watchlist(1, 2)));
  expect(h.store.requestSetSeen(movie(1), false)).toBe(false);
  expect(h.store.requestSetSeen(movie(3), true)).toBe(false);
  expect(h.store.requestSetSeen(movie(1), true)).toBe(true);
  expect(saved(h)).toEqual([[1, true], [2, false]]);
  expect(h.store.requestSetSeen(movie(1), true)).toBe(false);
  await flushPromises();
  expect(h.fake.setSeenCalls.map(c => [c.identity.providerId, c.seen])).toEqual([[1, true]]);
  h.fake.setSeenCalls[0].resolve(); await flushPromises();
  expect(h.store.getSnapshot().watchlist).toMatchObject({ confirmed: watchlist(-1, 2), phase: 'ready' });
  expect(h.store.requestSetSeen(movie(1), false)).toBe(true);
  expect(saved(h)).toEqual([[1, false], [2, false]]);
  expect(h.fake.profileCalls).toHaveLength(1);
  h.store.stop();
});

test('toggle twice then first fails keeps the later value', async () => {
  const h = await readyProfile(profile(snapshot(), watchlist(1)));
  expect(h.store.requestSetSeen(movie(1), true)).toBe(true);
  expect(h.store.requestSetSeen(movie(1), false)).toBe(true);
  expect(saved(h)).toEqual([[1, false]]);
  await flushPromises();
  expect(h.fake.setSeenCalls).toHaveLength(1);
  h.fake.setSeenCalls[0].reject(new Error('failed')); await flushPromises();
  expect(saved(h)).toEqual([[1, false]]);
  expect(h.fake.setSeenCalls.map(c => c.seen)).toEqual([true, false]);
  h.fake.setSeenCalls[1].resolve(); await flushPromises();
  expect(h.store.getSnapshot().watchlist.confirmed).toEqual(watchlist(1));
  h.store.stop();
});

test('toggle twice then second fails shows the first value', async () => {
  const h = await readyProfile(profile(snapshot(), watchlist(1)));
  h.store.requestSetSeen(movie(1), true); h.store.requestSetSeen(movie(1), false); await flushPromises();
  h.fake.setSeenCalls[0].resolve(); await flushPromises();
  expect(saved(h)).toEqual([[1, false]]);
  h.fake.setSeenCalls[1].reject(new Error('failed')); await flushPromises();
  expect(saved(h)).toEqual([[1, true]]);
  h.store.stop();
});

test('remove of a pending save waits for it and ends absent', async () => {
  for (const outcome of ['reject', 'resolve'] as const) {
    const h = await readyProfile();
    expect(h.store.requestSave(movie(3), false)).toBe(true);
    expect(h.store.requestRemove(movie(3))).toBe(true);
    expect(saved(h)).toEqual([]);
    expect(h.store.getSnapshot().watchlist.pending).toEqual([]);
    await flushPromises();
    expect(h.fake.saveCalls).toHaveLength(1);
    expect(h.fake.removeCalls).toHaveLength(0);
    if (outcome === 'reject') h.fake.saveCalls[0].reject(new Error('failed')); else h.fake.saveCalls[0].resolve(watchlist(3));
    await flushPromises();
    expect(saved(h)).toEqual([]);
    expect(h.fake.removeCalls.map(c => c.identity.providerId)).toEqual([3]);
    h.fake.removeCalls[0].resolve(); await flushPromises();
    expect(saved(h)).toEqual([]);
    expect(h.store.getSnapshot().watchlist.confirmed).toEqual(watchlist());
    h.store.stop();
  }
});

test('remove then save from Search re-adds the movie after the remove', async () => {
  const h = await readyProfile(profile(snapshot(), watchlist(-1)));
  expect(h.store.requestRemove(movie(1))).toBe(true);
  expect(h.store.requestSave(movie(1), false)).toBe(true);
  expect(saved(h)).toEqual([[1, false]]);
  await flushPromises(); h.fake.removeCalls[0].resolve(); await flushPromises();
  expect(h.fake.saveCalls.map(c => [c.identity.providerId, c.seen])).toEqual([[1, false]]);
  h.fake.saveCalls[0].resolve(watchlist(1)); await flushPromises();
  expect(h.store.getSnapshot().watchlist).toMatchObject({ confirmed: watchlist(1), pending: [] });
  h.store.stop();
});

test('pending remove frees a save slot', async () => {
  const h = await readyProfile(profile(snapshot(), watchlist(1, 2, 3, 4, 5, 6, 7, 8, 9, 10)));
  expect(h.store.getSnapshot().watchlist.canSave).toBe(false);
  expect(h.store.requestSave(movie(11), false)).toBe(false);
  expect(h.store.requestRemove(movie(4))).toBe(true);
  expect(h.store.getSnapshot().watchlist.canSave).toBe(true);
  expect(h.store.requestSave(movie(11), false)).toBe(true);
  expect(h.store.getSnapshot().watchlist.canSave).toBe(false);
  h.store.stop();
});

test('pending save appears in sorted position', async () => {
  const h = await readyProfile(profile(snapshot(), dated([1, '2020-01-01'], [2, '2010-01-01'])));
  expect(h.store.requestSave(movie(9, '2015-06-01'), false)).toBe(true);
  expect(ids(h)).toEqual([1, 9, 2]);
  expect(h.store.requestSave(movie(8, null), false)).toBe(true);
  expect(ids(h)).toEqual([8, 1, 9, 2]);
  h.store.stop();
});

test('remove and setSeen reject before the watchlist is confirmed or when inactive', async () => {
  const h = harness();
  expect(h.store.requestRemove(movie(1))).toBe(false);
  expect(h.store.requestSetSeen(movie(1), true)).toBe(false);
  h.store.start();
  expect(h.store.requestRemove(movie(1))).toBe(false);
  expect(h.store.requestSetSeen(movie(1), true)).toBe(false);
  h.fake.profileCalls[0].resolve(profile(snapshot(), watchlist(1))); await flushPromises();
  h.store.stop();
  expect(h.store.requestRemove(movie(1))).toBe(false);
  expect(h.store.requestSetSeen(movie(1), true)).toBe(false);
  expect(h.fake.removeCalls).toHaveLength(0);
  expect(h.fake.setSeenCalls).toHaveLength(0);
});

test('new guest abandons pending remove and setSeen', async () => {
  const h = await readyProfile(profile(snapshot(), watchlist(1, 2)));
  h.store.requestRemove(movie(1)); h.store.requestSetSeen(movie(2), true); await flushPromises();
  expect(h.fake.removeCalls).toHaveLength(1);
  h.sessions.createGuest();
  expect(h.fake.removeCalls[0].signal.aborted).toBe(true);
  expect(h.store.getSnapshot().watchlist).toMatchObject({ confirmed: null, movies: [], canSave: false });
  h.fake.removeCalls[0].resolve(); await flushPromises();
  expect(h.fake.setSeenCalls).toHaveLength(0);
  h.fake.profileCalls[1].resolve(profile(snapshot(), watchlist(1, 2))); await flushPromises();
  expect(saved(h)).toEqual([[1, false], [2, false]]);
  expect(h.store.getSnapshot().watchlist.confirmed).toEqual(watchlist(1, 2));
  h.store.stop();
});

const stored = (id: number, providerId: number, seen = false): WatchlistMovie => ({ ...movie(providerId), id, seen });
const idOnly = (id: number) => ({ id, title: 'Movie ' + id, releaseDate: '2013-01-01', posterImageUrl: null, overview: null });

test('id save merges with the confirmed entry', async () => {
  const h = await readyProfile(profile(snapshot(), { movies: [], limit: 10 }));
  expect(h.store.requestSave(idOnly(550), false)).toBe(true);
  expect(h.store.getSnapshot().watchlist.movies.map(m => [m.id, m.providerId])).toEqual([[550, undefined]]);
  expect(h.store.getSnapshot().watchlist.pending).toHaveLength(1);
  await flushPromises();
  expect(h.fake.saveCalls[0].identity).toEqual(idOnly(550));
  h.fake.saveCalls[0].resolve({ movies: [stored(550, 77)], limit: 10 }); await flushPromises();
  const view = h.store.getSnapshot().watchlist;
  expect(view.movies.map(m => [m.id, m.providerId])).toEqual([[550, 77]]);
  expect(view.pending).toEqual([]);
  h.store.stop();
});

test('a pending id save merges with a confirmed entry carrying both identities', async () => {
  const h = await readyProfile(profile(snapshot(), { movies: [], limit: 10 }));
  h.store.requestSave(movie(1), false);
  h.store.requestSave(idOnly(550), true);
  await flushPromises();
  // The first save's response already includes the second movie.
  h.fake.saveCalls[0].resolve({ movies: [stored(10, 1), stored(550, 77)], limit: 10 }); await flushPromises();
  const view = h.store.getSnapshot().watchlist;
  expect(view.movies.map(m => [m.id, m.providerId, m.seen]).sort()).toEqual([[10, 1, false], [550, 77, true]]);
  expect(view.pending.map(m => [m.id, m.providerId])).toEqual([[550, 77]]);
  h.store.stop();
});

test('two different id-only saves stay two entries', async () => {
  const h = await readyProfile(profile(snapshot(), { movies: [], limit: 10 }));
  expect(h.store.requestSave(idOnly(1), false)).toBe(true);
  expect(h.store.requestSave(idOnly(2), false)).toBe(true);
  expect(h.store.getSnapshot().watchlist.movies.map(m => m.id).sort()).toEqual([1, 2]);
  expect(h.store.getSnapshot().watchlist.pending).toHaveLength(2);
  h.store.stop();
});

test('id remove and setSeen apply to an entry confirmed with both identities', async () => {
  const h = await readyProfile(profile(snapshot(), { movies: [stored(550, 77), stored(551, 78)], limit: 10 }));
  expect(h.store.requestSetSeen({ id: 550 }, true)).toBe(true);
  expect(h.store.getSnapshot().watchlist.movies.find(m => m.id === 550)?.seen).toBe(true);
  await flushPromises();
  expect(h.fake.setSeenCalls[0].identity).toEqual({ id: 550 });
  h.fake.setSeenCalls[0].resolve(); await flushPromises();
  expect(h.store.getSnapshot().watchlist.confirmed?.movies.find(m => m.id === 550)?.seen).toBe(true);
  expect(h.store.requestRemove({ id: 550 })).toBe(true);
  expect(h.store.getSnapshot().watchlist.movies.map(m => m.id)).toEqual([551]);
  await flushPromises();
  expect(h.fake.removeCalls[0].identity).toEqual({ id: 550 });
  h.fake.removeCalls[0].resolve(); await flushPromises();
  expect(h.store.getSnapshot().watchlist.confirmed?.movies.map(m => m.id)).toEqual([551]);
  expect(h.store.requestRemove({ id: 550 })).toBe(false);
  expect(h.store.requestSetSeen({ id: 999 }, true)).toBe(false);
  h.store.stop();
});

test('refuses an id save already on the watchlist unless it upgrades to seen', async () => {
  const h = await readyProfile(profile(snapshot(), { movies: [stored(550, 77)], limit: 10 }));
  expect(h.store.requestSave(idOnly(550), false)).toBe(false);
  expect(h.store.requestSave(idOnly(550), true)).toBe(true);
  expect(h.store.getSnapshot().watchlist.movies).toHaveLength(1);
  expect(h.store.requestSave(idOnly(550), true)).toBe(false);
  h.store.stop();
});

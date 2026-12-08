import { UnfollowPerson } from './unfollow-person';
import { FollowPerson } from './follow-person';
import { GetProfile } from './get-profile';
import { SaveMovie } from './save-movie';
import type { PersonIdentity } from '../../domain/following';

test('use cases delegate identity and cancellation and propagate failures', async () => {
  const signal = new AbortController().signal;
  const identity: PersonIdentity = { provider: 'tmdb', providerId: 4139 };
  const snapshot = { people: [], limit: 3 };
  const repository = { unfollow: jest.fn(async (_identity: PersonIdentity, _signal: AbortSignal): Promise<void> => {}), follow: jest.fn(async (_identity: PersonIdentity, _signal: AbortSignal) => snapshot) };
  expect(await new FollowPerson(repository).execute(identity, signal)).toBe(snapshot);
  expect(repository.follow).toHaveBeenCalledWith(identity, signal);
  expect(await new UnfollowPerson(repository).execute(identity, signal)).toBeUndefined();
  expect(repository.unfollow).toHaveBeenCalledWith(identity, signal);
  repository.unfollow.mockRejectedValueOnce(new Error('delete'));
  await expect(new UnfollowPerson(repository).execute(identity, signal)).rejects.toThrow('delete');
  repository.follow.mockRejectedValueOnce(new Error('save'));
  await expect(new FollowPerson(repository).execute(identity, signal)).rejects.toThrow('save');
});

test('profile and save use cases delegate identity, seen and cancellation', async () => {
  const signal = new AbortController().signal;
  const profile = { following: { people: [], limit: 3 }, watchlist: { movies: [], limit: 10 } };
  const get = jest.fn(async (_signal: AbortSignal) => profile);
  const save = jest.fn(async (_identity: { provider: 'tmdb'; providerId: number }, _seen: boolean, _signal: AbortSignal) => profile.watchlist);
  expect(await new GetProfile({ get }).execute(signal)).toBe(profile);
  expect(get).toHaveBeenCalledWith(signal);
  expect(await new SaveMovie({ save, remove: jest.fn(), setSeen: jest.fn() }).execute({ provider: 'tmdb', providerId: 5 }, true, signal)).toBe(profile.watchlist);
  expect(save).toHaveBeenCalledWith({ provider: 'tmdb', providerId: 5 }, true, signal);
  save.mockRejectedValueOnce(new Error('save'));
  await expect(new SaveMovie({ save, remove: jest.fn(), setSeen: jest.fn() }).execute({ provider: 'tmdb', providerId: 5 }, false, signal)).rejects.toThrow('save');
});

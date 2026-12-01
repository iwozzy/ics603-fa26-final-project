import type { WatchlistRepository } from '../ports/watchlist-repository';
import { RemoveMovie } from './remove-movie';
import { SetMovieSeen } from './set-movie-seen';

test('RemoveMovie and SetMovieSeen delegate to the repository', async () => {
  const repository = { save: jest.fn(), remove: jest.fn(async () => {}), setSeen: jest.fn(async () => {}) } as unknown as WatchlistRepository;
  const signal = new AbortController().signal;
  await new RemoveMovie(repository).execute({ provider: 'tmdb', providerId: 5 }, signal);
  await new SetMovieSeen(repository).execute({ provider: 'tmdb', providerId: 6 }, true, signal);
  expect(repository.remove).toHaveBeenCalledWith({ provider: 'tmdb', providerId: 5 }, signal);
  expect(repository.setSeen).toHaveBeenCalledWith({ provider: 'tmdb', providerId: 6 }, true, signal);
});

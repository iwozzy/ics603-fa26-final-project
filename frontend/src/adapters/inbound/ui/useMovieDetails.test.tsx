import { act, renderHook } from '@testing-library/react-native';
import type { PropsWithChildren } from 'react';
import type { MovieDetailsRepository } from '../../../application/ports/movie-details-repository';
import { GetMovieDetails } from '../../../application/use-cases/get-movie-details';
import type { MovieDetails } from '../../../domain/movie-details';
import { MovieDetailsContext } from './MovieDetailsContext';
import { useMovieDetails } from './useMovieDetails';

class DeferredDetails implements MovieDetailsRepository {
  readonly calls: { id: number; signal: AbortSignal; resolve(value: MovieDetails): void; reject(error: Error): void }[] = [];
  get(id: number, signal: AbortSignal): Promise<MovieDetails> { return new Promise((resolve, reject) => this.calls.push({ id, signal, resolve, reject })); }
}
const details = (id: number): MovieDetails => ({ id, title: 'Movie ' + id, overview: null, posterImageUrl: null, releaseDate: '2022-08-03', credits: [] });

function setup(initial: number | null) {
  const repository = new DeferredDetails();
  const ports = { getMovieDetails: new GetMovieDetails(repository) };
  const wrapper = ({ children }: PropsWithChildren) => <MovieDetailsContext.Provider value={ports}>{children}</MovieDetailsContext.Provider>;
  return { repository, hook: renderHook(({ id }: { id: number | null }) => useMovieDetails(id), { wrapper, initialProps: { id: initial } }) };
}

it('does not fetch without a movie', async () => {
  const { repository, hook } = setup(null);
  const { result } = await hook;
  expect(result.current).toEqual({ status: 'loading' });
  expect(repository.calls).toHaveLength(0);
});

it('aborts the previous request when the id changes and ignores its result', async () => {
  const { repository, hook } = setup(1);
  const { result, rerender } = await hook;
  expect(result.current).toEqual({ status: 'loading' });
  await rerender({ id: 2 });
  expect(repository.calls.map(c => c.id)).toEqual([1, 2]);
  expect(repository.calls[0].signal.aborted).toBe(true);
  await act(() => repository.calls[0].resolve(details(1)));
  expect(result.current).toEqual({ status: 'loading' });
  await act(() => repository.calls[1].resolve(details(2)));
  expect(result.current).toEqual({ status: 'loaded', details: details(2) });
});

it('reports loading, then loaded', async () => {
  const { repository, hook } = setup(1);
  const { result } = await hook;
  expect(result.current).toEqual({ status: 'loading' });
  await act(() => repository.calls[0].resolve(details(1)));
  expect(result.current).toEqual({ status: 'loaded', details: details(1) });
});

it('reports failed when the request rejects', async () => {
  const { repository, hook } = setup(1);
  const { result } = await hook;
  await act(() => repository.calls[0].reject(new Error('failed')));
  expect(result.current).toEqual({ status: 'failed' });
});

it('counts a failure for another movie as loading', async () => {
  const { repository, hook } = setup(1);
  const { result, rerender } = await hook;
  await act(() => repository.calls[0].reject(new Error('failed')));
  await rerender({ id: 2 });
  expect(result.current).toEqual({ status: 'loading' });
});

it('aborts on unmount', async () => {
  const { repository, hook } = setup(1);
  const { unmount } = await hook;
  await unmount();
  expect(repository.calls[0].signal.aborted).toBe(true);
});

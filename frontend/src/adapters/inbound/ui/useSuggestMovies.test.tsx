import { act, renderHook } from '@testing-library/react-native';
import type { PropsWithChildren } from 'react';
import { SuggestMovies } from '../../../application/use-cases/suggest-movies';
import { movie } from '../../../test-utils/fakes/following';
import { DeferredSuggestionRepository } from '../../../test-utils/fakes/movie-suggestions';
import { MovieSuggestionsContext } from './MovieSuggestionsContext';
import { useSuggestMovies } from './useSuggestMovies';

async function setup() {
  const repository = new DeferredSuggestionRepository();
  const value = { suggestMovies: new SuggestMovies(repository) };
  const wrapper = ({ children }: PropsWithChildren) => <MovieSuggestionsContext.Provider value={value}>{children}</MovieSuggestionsContext.Provider>;
  const hook = await renderHook(useSuggestMovies, { wrapper });
  const cast = () => act(() => { hook.result.current.cast(); });
  return { repository, cast, ...hook };
}

test('idle → casting → results', async () => {
  const h = await setup();
  expect(h.result.current).toMatchObject({ phase: 'idle', movies: [] });
  await h.cast();
  expect(h.result.current.phase).toBe('casting');
  await act(() => { h.repository.calls[0].resolve([movie(1), movie(2)]); });
  expect(h.result.current).toMatchObject({ phase: 'results', movies: [movie(1), movie(2)] });
});

test('empty list → blank', async () => {
  const h = await setup();
  await h.cast();
  await act(() => { h.repository.calls[0].resolve([]); });
  expect(h.result.current).toMatchObject({ phase: 'blank', movies: [] });
});

test('failure → blank', async () => {
  const h = await setup();
  await h.cast();
  await act(() => { h.repository.calls[0].reject(new Error('offline')); });
  expect(h.result.current).toMatchObject({ phase: 'blank', movies: [] });
});

test('second press sends nothing', async () => {
  const h = await setup();
  await act(() => { h.result.current.cast(); h.result.current.cast(); });
  await h.cast();
  await act(() => { h.repository.calls[0].resolve([movie(1)]); });
  await h.cast();
  expect(h.repository.calls).toHaveLength(1);
  expect(h.result.current.phase).toBe('results');
});

test('a press after a blank result sends nothing', async () => {
  const h = await setup();
  await h.cast();
  await act(() => { h.repository.calls[0].reject(new Error('offline')); });
  await h.cast();
  expect(h.repository.calls).toHaveLength(1);
});

test('unmount aborts the request', async () => {
  const h = await setup();
  await h.cast();
  await h.unmount();
  expect(h.repository.calls[0].signal.aborted).toBe(true);
});

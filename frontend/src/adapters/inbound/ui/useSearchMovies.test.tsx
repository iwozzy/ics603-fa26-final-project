import { act, renderHook } from '@testing-library/react-native';
import { DeferredMovieRepository, extractedTitle, movieResult } from '../../../test-utils/fakes/movie-search';
import { moviePortsWrapper } from '../../../test-utils/renderMovieSearch';
import { useSearchMovies } from './useSearchMovies';

async function setup() {
  const repository = new DeferredMovieRepository();
  const hook = await renderHook(useSearchMovies, { wrapper: moviePortsWrapper(repository) });
  async function submit(query: string) {
    await act(() => { hook.result.current.setDraft(query); });
    await act(() => { void hook.result.current.submit(); });
  }
  return { repository, ...hook, submit };
}

test('test_latest_submission_wins_even_after_old_failure', async () => {
  const h = await setup();
  await h.submit('A'); await h.submit('B');
  await act(() => h.repository.calls[1].resolve(movieResult('B')));
  await act(() => h.repository.calls[0].reject(new Error('old failure')));
  expect(h.result.current).toMatchObject({ phase: 'results', submittedQuery: 'B', movies: movieResult('B').movies });
  expect(h.repository.calls[0].signal.aborted).toBe(true);
});

test.each(['clear', 'unmount'])('test_clear_or_unmount_invalidates_pending_completion %s', async kind => {
  const h = await setup(); await h.submit('A');
  if (kind === 'clear') await act(() => h.result.current.setDraft('')); else await h.unmount();
  expect(h.repository.calls[0].signal.aborted).toBe(true);
  await act(() => h.repository.calls[0].resolve(movieResult('A')));
  if (kind === 'clear') expect(h.result.current).toMatchObject({ draft: '', phase: 'initial', movies: [] });
});

test('test_duplicate_pending_query_is_ignored', async () => {
  const h = await setup(); await h.submit(' A '); await h.submit('A');
  expect(h.repository.calls).toHaveLength(1);
  await act(() => h.repository.calls[0].resolve(movieResult('A')));
  await act(() => h.result.current.setDraft('edit'));
  expect(h.result.current.movies).toEqual(movieResult('A').movies);
});

test.each(['empty', 'error', 'invalid'])('completion leaves a blank list %s', async kind => {
  const h = await setup(); await h.submit('A');
  if (kind === 'empty') await act(() => h.repository.calls[0].resolve({ query: 'A', movies: [] }));
  if (kind === 'error') await act(() => h.repository.calls[0].reject(new Error('failure')));
  if (kind === 'invalid') {
    await h.submit('😀'.repeat(2001));
    expect(h.repository.calls).toHaveLength(1);
    expect(h.repository.calls[0].signal.aborted).toBe(true);
    await act(() => h.repository.calls[0].resolve(movieResult('A')));
  }
  expect(h.result.current).toMatchObject({ phase: 'blank', movies: [] });
});

test('reset aborts a retained screen search and ignores late movieResults', async () => {
  const h = await setup(); await h.submit('A');
  await act(() => h.result.current.reset());
  expect(h.result.current).toMatchObject({ draft: '', submittedQuery: '', phase: 'initial', movies: [] });
  expect(h.repository.calls[0].signal.aborted).toBe(true);
  await act(() => h.repository.calls[0].resolve(movieResult('A')));
  expect(h.result.current.movies).toEqual([]);
});

test('hook accepts a 2000-code-point note and submits it', async () => {
  const h = await setup();
  const note = 'é'.repeat(2000);
  await h.submit(note);
  expect(h.repository.calls.map(call => call.query)).toEqual([note]);
  expect(h.result.current).toMatchObject({ phase: 'loading', submittedQuery: note });
  await act(() => h.repository.calls[0].resolve({ query: note, movies: [extractedTitle('Whiplash')] }));
  expect(h.result.current).toMatchObject({ phase: 'results', movies: [extractedTitle('Whiplash')] });
});

test('hook rejects a note over 2000 code points without searching', async () => {
  const h = await setup();
  await h.submit('é'.repeat(2001));
  expect(h.repository.calls).toHaveLength(0);
  expect(h.result.current).toMatchObject({ phase: 'blank', movies: [] });
});

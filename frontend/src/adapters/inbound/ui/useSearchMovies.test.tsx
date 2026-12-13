import { act, renderHook } from '@testing-library/react-native';
import { DeferredMovieRepository, movieResult } from '../../../test-utils/fakes/movie-search';
import { moviePortsWrapper } from '../../../test-utils/renderMovieSearch';
import { MAX_PHOTO_BYTES } from '../../../domain/movie-photo';
import { resultSetKey, useSearchMovies } from './useSearchMovies';

async function setup() {
  const repository = new DeferredMovieRepository();
  const hook = await renderHook(useSearchMovies, { wrapper: moviePortsWrapper(repository) });
  async function submit(query: string) {
    await act(() => { hook.result.current.setDraft(query); });
    await act(() => { void hook.result.current.submit(); });
  }
  async function attach(image: Blob) { await act(() => { hook.result.current.attach(image); }); }
  async function submitCurrent() { await act(() => { void hook.result.current.submit(); }); }
  return { repository, ...hook, submit, attach, submitCurrent };
}
const jpeg = () => new Blob([new Uint8Array([0xff, 0xd8, 0xff, 0xe0])], { type: 'image/jpeg' });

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
  const validated = movieResult('Whiplash').movies;
  await act(() => h.repository.calls[0].resolve({ query: note, movies: validated }));
  expect(h.result.current).toMatchObject({ phase: 'results', movies: validated });
});

test('hook rejects a note over 2000 code points without searching', async () => {
  const h = await setup();
  await h.submit('é'.repeat(2001));
  expect(h.repository.calls).toHaveLength(0);
  expect(h.result.current).toMatchObject({ phase: 'blank', movies: [] });
});

test('attach clears draft and does not search', async () => {
  const h = await setup();
  await act(() => h.result.current.setDraft('x'));
  const image = jpeg();
  await h.attach(image);
  expect(h.result.current).toMatchObject({ draft: '', phase: 'initial', attachment: { id: 1, kind: 'image', image } });
  expect(h.repository.calls).toHaveLength(0);
  expect(h.repository.photoCalls).toHaveLength(0);
});

test('oversized attach is ignored; an image at the cap attaches', async () => {
  const h = await setup();
  await act(() => h.result.current.setDraft('kept'));
  await h.attach(new Blob([new Uint8Array(MAX_PHOTO_BYTES + 1)]));
  expect(h.result.current).toMatchObject({ draft: 'kept', attachment: null });
  const atCap = new Blob([new Uint8Array(MAX_PHOTO_BYTES)]);
  await h.attach(atCap);
  const attached = h.result.current.attachment;
  expect(attached?.kind === 'image' ? attached.image : null).toBe(atCap);
});

test('a new attachment replaces the chip', async () => {
  const h = await setup();
  await h.attach(jpeg());
  const second = jpeg();
  await h.attach(second);
  expect(h.result.current.attachment).toEqual({ id: 2, kind: 'image', image: second });
});

test('submit with attachment and text sends only the photo', async () => {
  const h = await setup();
  const image = jpeg();
  await h.attach(image);
  await act(() => h.result.current.setDraft('Whiplash'));
  await h.submitCurrent();
  expect(h.repository.calls).toHaveLength(0);
  expect(h.repository.photoCalls.map(call => call.image)).toEqual([image]);
  expect(h.result.current).toMatchObject({ phase: 'loading', draft: 'Whiplash', submittedAttachmentId: 1 });
  expect(resultSetKey(h.result.current)).toBe('photo:1');
  await act(() => h.repository.photoCalls[0].resolve({ movies: movieResult('Whiplash').movies }));
  expect(h.result.current).toMatchObject({ phase: 'results', movies: movieResult('Whiplash').movies });
});

test('duplicate photo submit while loading is ignored; resubmitting after results searches again', async () => {
  const h = await setup();
  await h.attach(jpeg());
  await h.submitCurrent(); await h.submitCurrent();
  expect(h.repository.photoCalls).toHaveLength(1);
  await act(() => h.repository.photoCalls[0].resolve({ movies: movieResult('A').movies }));
  await h.submitCurrent();
  expect(h.repository.photoCalls).toHaveLength(2);
});

test('attach during loading does not cancel the running search', async () => {
  const h = await setup();
  await h.attach(jpeg());
  await h.submitCurrent();
  await h.attach(jpeg());
  expect(h.repository.photoCalls[0].signal.aborted).toBe(false);
  expect(h.result.current).toMatchObject({ phase: 'loading', attachment: { id: 2 } });
  await act(() => h.repository.photoCalls[0].resolve({ movies: movieResult('First').movies }));
  expect(h.result.current).toMatchObject({ phase: 'results', movies: movieResult('First').movies, attachment: { id: 2 } });
  await h.submitCurrent();
  expect(h.repository.photoCalls).toHaveLength(2);
  expect(h.result.current).toMatchObject({ submittedAttachmentId: 2 });
  await act(() => h.repository.photoCalls[1].resolve({ movies: movieResult('Second').movies }));
  expect(h.result.current.movies).toEqual(movieResult('Second').movies);
});

test('a new chip can be submitted while the previous photo search is loading', async () => {
  const h = await setup();
  await h.attach(jpeg());
  await h.submitCurrent();
  await h.attach(jpeg());
  await h.submitCurrent();
  expect(h.repository.photoCalls).toHaveLength(2);
  expect(h.repository.photoCalls[0].signal.aborted).toBe(true);
  await act(() => h.repository.photoCalls[0].resolve({ movies: movieResult('Stale').movies }));
  expect(h.result.current.phase).toBe('loading');
  await act(() => h.repository.photoCalls[1].resolve({ movies: movieResult('Fresh').movies }));
  expect(h.result.current.movies).toEqual(movieResult('Fresh').movies);
});

test('removeAttachment with empty draft resets and aborts', async () => {
  const h = await setup();
  await h.attach(jpeg());
  await h.submitCurrent();
  await act(() => h.result.current.removeAttachment());
  expect(h.result.current).toMatchObject({ phase: 'initial', movies: [], attachment: null, submittedAttachmentId: null });
  expect(h.repository.photoCalls[0].signal.aborted).toBe(true);
  await act(() => h.repository.photoCalls[0].resolve({ movies: movieResult('Late').movies }));
  expect(h.result.current.movies).toEqual([]);
});

test('removeAttachment after results with empty draft returns to initial', async () => {
  const h = await setup();
  await h.attach(jpeg());
  await h.submitCurrent();
  await act(() => h.repository.photoCalls[0].resolve({ movies: movieResult('A').movies }));
  await act(() => h.result.current.removeAttachment());
  expect(h.result.current).toMatchObject({ phase: 'initial', movies: [], attachment: null });
});

test('removeAttachment with text keeps results', async () => {
  const h = await setup();
  await h.attach(jpeg());
  await act(() => h.result.current.setDraft('Whiplash'));
  await h.submitCurrent();
  await act(() => h.repository.photoCalls[0].resolve({ movies: movieResult('A').movies }));
  await act(() => h.result.current.removeAttachment());
  expect(h.result.current).toMatchObject({ phase: 'results', movies: movieResult('A').movies, attachment: null, draft: 'Whiplash' });
});

test('clearing text keeps the chip', async () => {
  const h = await setup();
  await h.attach(jpeg());
  await act(() => h.result.current.setDraft('a'));
  await act(() => h.result.current.setDraft(''));
  expect(h.result.current).toMatchObject({ draft: '', phase: 'initial', attachment: { id: 1 } });
});

test('clearing text keeps a chip and its loading search', async () => {
  const h = await setup();
  await h.attach(jpeg());
  await h.submitCurrent();
  await act(() => h.result.current.setDraft('a'));
  await act(() => h.result.current.setDraft(''));
  expect(h.result.current).toMatchObject({ phase: 'loading', attachment: { id: 1 } });
  expect(h.repository.photoCalls[0].signal.aborted).toBe(false);
});

test('plain search after chip removed', async () => {
  const h = await setup();
  await h.attach(jpeg());
  await act(() => h.result.current.setDraft('Whiplash'));
  await act(() => h.result.current.removeAttachment());
  await h.submitCurrent();
  expect(h.repository.photoCalls).toHaveLength(0);
  expect(h.repository.calls.map(call => call.query)).toEqual(['Whiplash']);
  expect(h.result.current).toMatchObject({ submittedQuery: 'Whiplash', submittedAttachmentId: null });
  expect(resultSetKey(h.result.current)).toBe('Whiplash');
});

test('a failed photo search leaves a blank list', async () => {
  const h = await setup();
  await h.attach(jpeg());
  await h.submitCurrent();
  await act(() => h.repository.photoCalls[0].reject(new Error('failure')));
  expect(h.result.current).toMatchObject({ phase: 'blank', movies: [], attachment: { id: 1 } });
});

const note = 'Alien\nHeat\n' + 'x'.repeat(30);
async function attachNote(h: Awaited<ReturnType<typeof setup>>, text: string) { await act(() => { h.result.current.attachNote(text); }); }

test('attachNote shows a note chip and clears the draft', async () => {
  const h = await setup();
  await act(() => h.result.current.setDraft('typed'));
  await attachNote(h, note);
  expect(h.result.current).toMatchObject({ draft: '', phase: 'initial', attachment: { kind: 'note', text: note } });
  expect(h.repository.calls).toHaveLength(0);
});

test('submitting with a note chip searches the note as text and ignores typed text', async () => {
  const h = await setup();
  await attachNote(h, note);
  await act(() => h.result.current.setDraft('typed'));
  await h.submitCurrent();
  expect(h.repository.calls.map(call => call.query)).toEqual([note]);
  expect(h.repository.photoCalls).toHaveLength(0);
  expect(h.result.current).toMatchObject({ phase: 'loading', submittedQuery: note, submittedAttachmentId: null, draft: 'typed' });
  // The same note while it runs is a duplicate.
  await h.submitCurrent();
  expect(h.repository.calls).toHaveLength(1);
  await act(() => h.repository.calls[0].resolve(movieResult('Alien')));
  expect(h.result.current).toMatchObject({ phase: 'results', movies: movieResult('Alien').movies });
});

test('a note replaces an image chip, and an image replaces a note chip', async () => {
  const h = await setup();
  await h.attach(jpeg());
  await attachNote(h, note);
  expect(h.result.current.attachment).toMatchObject({ kind: 'note', text: note });
  const image = jpeg();
  await h.attach(image);
  expect(h.result.current.attachment).toMatchObject({ kind: 'image', image });
});

test('a note past the query limit submits to a silent blank without a request', async () => {
  const h = await setup();
  await attachNote(h, 'n'.repeat(2001));
  await h.submitCurrent();
  expect(h.result.current).toMatchObject({ phase: 'blank', movies: [] });
  expect(h.repository.calls).toHaveLength(0);
  expect(h.repository.photoCalls).toHaveLength(0);
});

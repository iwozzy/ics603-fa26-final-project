import { useCallback, useContext, useEffect, useRef, useState } from 'react';
import { MAX_PHOTO_BYTES } from '../../../domain/movie-photo';
import { normalizeMovieQuery } from '../../../domain/search';
import type { MovieSearchCandidate, MovieSearchResult } from '../../../domain/movie-search';
import { MoviesSearchContext } from './MoviesSearchContext';

/** The composer's one chip: an attached photo, or a pasted note searched as text. */
export type MovieAttachment =
  | { readonly id: number; readonly kind: 'image'; readonly image: Blob }
  | { readonly id: number; readonly kind: 'note'; readonly text: string };
export interface MovieSearchState {
  draft: string;
  submittedQuery: string;
  phase: 'initial' | 'loading' | 'results' | 'blank';
  movies: readonly MovieSearchCandidate[];
  attachment: MovieAttachment | null;
  submittedAttachmentId: number | null;
}
const initial: MovieSearchState = { draft: '', submittedQuery: '', phase: 'initial', movies: [], attachment: null, submittedAttachmentId: null };

const photoKey = (id: number) => 'photo:' + id;
// Identifies the shown result set: the submitted photo, else the submitted query.
export function resultSetKey(state: Pick<MovieSearchState, 'submittedAttachmentId' | 'submittedQuery'>): string {
  return state.submittedAttachmentId !== null ? photoKey(state.submittedAttachmentId) : state.submittedQuery;
}

export interface MovieSearchControls { setDraft(value: string): void; submit(): Promise<void>; reset(): void; attach(image: Blob): void; attachNote(text: string): void; removeAttachment(): void; searchFor(query: string): Promise<void>; }

export function useSearchMovies(): MovieSearchState & MovieSearchControls {
  const ports = useContext(MoviesSearchContext);
  if (!ports) throw new Error('MoviesSearchContext is required');
  const { searchMovies } = ports;
  const [state, setState] = useState<MovieSearchState>(initial);
  const draft = useRef('');
  const attachment = useRef<MovieAttachment | null>(null);
  const attachmentIds = useRef(0);
  const generation = useRef(0);
  const mounted = useRef(true);
  // key is photoKey(id) for a photo search, else the normalized query.
  const pending = useRef<{ key: string; controller: AbortController } | undefined>(undefined);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; generation.current = generation.current + 1; pending.current?.controller.abort(); };
  }, []);

  const reset = useCallback(() => {
    draft.current = '';
    attachment.current = null;
    generation.current++;
    pending.current?.controller.abort(); pending.current = undefined;
    setState(initial);
  }, []);
  // The pane resets only once both the text and the chip are gone.
  const setDraft = useCallback((value: string) => {
    draft.current = value;
    if (value === '' && attachment.current === null) reset();
    else setState(previous => ({ ...previous, draft: value }));
  }, [reset]);
  // Attaching never cancels a running search; its results still arrive.
  const replaceAttachment = useCallback((next: MovieAttachment) => {
    attachment.current = next;
    draft.current = '';
    setState(previous => ({ ...previous, draft: '', attachment: next }));
  }, []);
  const attach = useCallback((image: Blob) => {
    if (image.size > MAX_PHOTO_BYTES) return;
    replaceAttachment({ id: ++attachmentIds.current, kind: 'image', image });
  }, [replaceAttachment]);
  // A pasted note becomes a chip like a photo; it is searched as text.
  const attachNote = useCallback((text: string) => {
    replaceAttachment({ id: ++attachmentIds.current, kind: 'note', text });
  }, [replaceAttachment]);
  const removeAttachment = useCallback(() => {
    attachment.current = null;
    if (draft.current === '') reset();
    else setState(previous => ({ ...previous, attachment: null }));
  }, [reset]);

  const run = useCallback(async (key: string, submitted: Pick<MovieSearchState, 'submittedQuery' | 'submittedAttachmentId'>, search: (signal: AbortSignal) => Promise<MovieSearchResult>) => {
    const current = ++generation.current;
    pending.current?.controller.abort();
    const controller = new AbortController();
    pending.current = { key, controller };
    setState(previous => ({ ...previous, ...submitted, phase: 'loading', movies: [] }));
    try {
      const result = await search(controller.signal);
      if (mounted.current && generation.current === current) setState(previous => ({ ...previous, phase: result.movies.length ? 'results' : 'blank', movies: result.movies }));
    } catch {
      if (mounted.current && generation.current === current) setState(previous => ({ ...previous, phase: 'blank', movies: [] }));
    } finally {
      if (generation.current === current) pending.current = undefined;
    }
  }, []);

  const submit = useCallback(async () => {
    const chip = attachment.current;
    // With a chip, the chip wins and the typed text stays in the composer.
    if (chip?.kind === 'image') {
      if (pending.current?.key === photoKey(chip.id)) return;
      await run(photoKey(chip.id), { submittedQuery: '', submittedAttachmentId: chip.id }, signal => searchMovies.executePhoto(chip.image, signal));
      return;
    }
    const raw = chip?.kind === 'note' ? chip.text : draft.current;
    if (pending.current?.key === raw.trim()) return;
    let query: string;
    try { query = normalizeMovieQuery(raw); }
    catch {
      generation.current++;
      pending.current?.controller.abort(); pending.current = undefined;
      setState(previous => ({ ...previous, submittedQuery: raw.trim(), submittedAttachmentId: null, phase: 'blank', movies: [] }));
      return;
    }
    await run(query, { submittedQuery: query, submittedAttachmentId: null }, signal => searchMovies.execute(query, signal));
  }, [run, searchMovies]);
  // An example tap: ignored while a search runs; otherwise it drops any chip and searches the text.
  const searchFor = useCallback(async (query: string) => {
    if (pending.current) return;
    attachment.current = null;
    draft.current = query;
    setState(previous => ({ ...previous, draft: query, attachment: null }));
    await submit();
  }, [submit]);
  return { ...state, setDraft, submit, reset, attach, attachNote, removeAttachment, searchFor };
}

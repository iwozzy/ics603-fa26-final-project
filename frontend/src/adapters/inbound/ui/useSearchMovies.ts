import { useCallback, useContext, useEffect, useRef, useState } from 'react';
import { normalizeMovieQuery } from '../../../domain/search';
import type { MovieSearchCandidate } from '../../../domain/movie-search';
import { MoviesSearchContext } from './MoviesSearchContext';

export interface MovieSearchState { draft: string; submittedQuery: string; phase: 'initial' | 'loading' | 'results' | 'blank'; movies: readonly MovieSearchCandidate[]; }
const initial: MovieSearchState = { draft: '', submittedQuery: '', phase: 'initial', movies: [] };

export function useSearchMovies(): MovieSearchState & { setDraft(value: string): void; submit(): Promise<void>; reset(): void } {
  const ports = useContext(MoviesSearchContext);
  if (!ports) throw new Error('MoviesSearchContext is required');
  const { searchMovies } = ports;
  const [state, setState] = useState<MovieSearchState>(initial);
  const draft = useRef('');
  const generation = useRef(0);
  const mounted = useRef(true);
  const pending = useRef<{ query: string; controller: AbortController } | undefined>(undefined);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; generation.current = generation.current + 1; pending.current?.controller.abort(); };
  }, []);

  const reset = useCallback(() => {
    draft.current = '';
    generation.current++;
    pending.current?.controller.abort(); pending.current = undefined;
    setState(initial);
  }, []);
  const setDraft = useCallback((value: string) => {
    draft.current = value;
    if (value === '') reset();
    else setState(previous => ({ ...previous, draft: value }));
  }, [reset]);

  const submit = useCallback(async () => {
    const raw = draft.current;
    if (pending.current?.query === raw.trim()) return;
    const current = ++generation.current;
    pending.current?.controller.abort(); pending.current = undefined;
    let query: string;
    try { query = normalizeMovieQuery(raw); }
    catch { setState(previous => ({ ...previous, submittedQuery: raw.trim(), phase: 'blank', movies: [] })); return; }
    const controller = new AbortController();
    pending.current = { query, controller };
    setState(previous => ({ ...previous, submittedQuery: query, phase: 'loading', movies: [] }));
    try {
      const result = await searchMovies.execute(query, controller.signal);
      if (mounted.current && generation.current === current) setState(previous => ({ ...previous, phase: result.movies.length ? 'results' : 'blank', movies: result.movies }));
    } catch {
      if (mounted.current && generation.current === current) setState(previous => ({ ...previous, phase: 'blank', movies: [] }));
    } finally {
      if (generation.current === current) pending.current = undefined;
    }
  }, [searchMovies]);
  return { ...state, setDraft, submit, reset };
}

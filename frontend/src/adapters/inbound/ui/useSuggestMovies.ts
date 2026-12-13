import { useCallback, useContext, useEffect, useRef, useState } from 'react';
import type { MovieSearchCandidate } from '../../../domain/movie-search';
import { MovieSuggestionsContext } from './MovieSuggestionsContext';

export type SuggestPhase = 'idle' | 'casting' | 'results' | 'blank';

/**
 * One cast per page load: the first press sends the request, later presses do nothing.
 * The request outlives tab switches and screen changes; only unmounting (a reload) aborts it.
 */
export function useSuggestMovies(): { phase: SuggestPhase; movies: readonly MovieSearchCandidate[]; cast(): void } {
  const ports = useContext(MovieSuggestionsContext);
  if (!ports) throw new Error('MovieSuggestionsContext is required');
  const { suggestMovies } = ports;
  const [state, setState] = useState<{ phase: SuggestPhase; movies: readonly MovieSearchCandidate[] }>({ phase: 'idle', movies: [] });
  // A ref, not state, so two presses in one frame still send one request.
  const cast = useRef(false);
  const controller = useRef<AbortController | null>(null);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; controller.current?.abort(); };
  }, []);
  const start = useCallback(() => {
    if (cast.current) return;
    cast.current = true;
    const request = new AbortController();
    controller.current = request;
    setState({ phase: 'casting', movies: [] });
    suggestMovies.execute(request.signal).then(
      movies => { if (mounted.current) setState(movies.length > 0 ? { phase: 'results', movies } : { phase: 'blank', movies: [] }); },
      () => { if (mounted.current) setState({ phase: 'blank', movies: [] }); },
    );
  }, [suggestMovies]);
  return { ...state, cast: start };
}

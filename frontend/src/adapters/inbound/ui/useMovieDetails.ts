import { useContext, useEffect, useState } from 'react';
import type { MovieDetails } from '../../../domain/movie-details';
import { MovieDetailsContext } from './MovieDetailsContext';

export type MovieDetailsState = { status: 'loading' } | { status: 'failed' } | { status: 'loaded'; details: MovieDetails };

type Result = { id: number; status: 'failed' } | { id: number; status: 'loaded'; details: MovieDetails };

/** Details for the open movie; a result for another movie, or no movie, counts as loading. */
export function useMovieDetails(movieId: number | null): MovieDetailsState {
  const ports = useContext(MovieDetailsContext);
  if (!ports) throw new Error('MovieDetailsContext is required');
  const { getMovieDetails } = ports;
  const [result, setResult] = useState<Result | null>(null);
  useEffect(() => {
    if (movieId === null) return;
    const controller = new AbortController();
    getMovieDetails.execute(movieId, controller.signal).then(
      details => { if (!controller.signal.aborted) setResult({ id: movieId, status: 'loaded', details }); },
      () => { if (!controller.signal.aborted) setResult({ id: movieId, status: 'failed' }); },
    );
    return () => { controller.abort(); };
  }, [movieId, getMovieDetails]);
  if (result === null || result.id !== movieId) return { status: 'loading' };
  return result.status === 'loaded' ? { status: 'loaded', details: result.details } : { status: 'failed' };
}

import { useContext, useEffect, useState } from 'react';
import type { MovieDetails } from '../../../domain/movie-details';
import { MovieDetailsContext } from './MovieDetailsContext';

/** Details for the open movie; null while loading, after a failure, or with no movie. */
export function useMovieDetails(movieId: number | null): MovieDetails | null {
  const ports = useContext(MovieDetailsContext);
  if (!ports) throw new Error('MovieDetailsContext is required');
  const { getMovieDetails } = ports;
  const [loaded, setLoaded] = useState<MovieDetails | null>(null);
  useEffect(() => {
    if (movieId === null) return;
    const controller = new AbortController();
    getMovieDetails.execute(movieId, controller.signal).then(
      details => { if (!controller.signal.aborted) setLoaded(details); },
      () => {},
    );
    return () => { controller.abort(); };
  }, [movieId, getMovieDetails]);
  return loaded !== null && loaded.id === movieId ? loaded : null;
}

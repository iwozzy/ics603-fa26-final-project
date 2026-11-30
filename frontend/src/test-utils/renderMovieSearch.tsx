import type { PropsWithChildren, ReactElement } from 'react';
import { render } from '@testing-library/react-native';
import type { MovieSearchRepository } from '../application/ports/movie-search-repository';
import { SearchMovies } from '../application/use-cases/search-movies';
import { MoviesSearchContext } from '../adapters/inbound/ui/MoviesSearchContext';
export function moviePortsWrapper(repository: MovieSearchRepository) {
  const searchMovies = new SearchMovies(repository);
  return function Wrapper({ children }: PropsWithChildren) { return <MoviesSearchContext.Provider value={{ searchMovies }}>{children}</MoviesSearchContext.Provider>; };
}
export function renderMovieSearch(element: ReactElement, repository: MovieSearchRepository) { return render(element, { wrapper: moviePortsWrapper(repository) }); }

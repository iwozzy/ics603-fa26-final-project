import { createContext } from 'react';
import type { SearchMovies } from '../../../application/use-cases/search-movies';
export const MoviesSearchContext = createContext<{ searchMovies: SearchMovies } | null>(null);

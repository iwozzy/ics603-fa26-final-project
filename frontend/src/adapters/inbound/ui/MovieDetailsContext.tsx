import { createContext } from 'react';
import type { GetMovieDetails } from '../../../application/use-cases/get-movie-details';
export const MovieDetailsContext = createContext<{ getMovieDetails: GetMovieDetails } | null>(null);

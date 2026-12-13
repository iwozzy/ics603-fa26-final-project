import { createContext } from 'react';
import type { SuggestMovies } from '../../../application/use-cases/suggest-movies';
export const MovieSuggestionsContext = createContext<{ suggestMovies: SuggestMovies } | null>(null);

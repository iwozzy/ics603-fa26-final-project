export interface MovieSearchCandidate { readonly provider: 'tmdb'; readonly providerId: number; readonly title: string; readonly releaseDate: string | null; readonly posterImageUrl: string | null; readonly overview: string | null; }
// An unverified title extracted from a pasted note: no catalog identity, so no actions.
export interface ExtractedMovieTitle { readonly provider: null; readonly providerId: null; readonly title: string; readonly releaseDate: null; readonly posterImageUrl: null; readonly overview: null; }
export type MovieSearchItem = MovieSearchCandidate | ExtractedMovieTitle;
export function isCatalogMovie(item: MovieSearchItem): item is MovieSearchCandidate { return item.provider !== null && item.providerId !== null; }
export interface MovieSearchResult { readonly query: string; readonly movies: readonly MovieSearchItem[]; }

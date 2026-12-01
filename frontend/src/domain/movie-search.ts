export interface MovieSearchCandidate { readonly provider: 'tmdb'; readonly providerId: number; readonly title: string; readonly releaseYear: number | null; readonly posterImageUrl: string | null; readonly overview: string | null; }
export interface MovieSearchResult { readonly query: string; readonly movies: readonly MovieSearchCandidate[]; }

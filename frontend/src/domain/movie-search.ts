export interface MovieSearchCandidate { readonly provider: 'tmdb'; readonly providerId: number; readonly title: string; readonly releaseDate: string | null; readonly posterImageUrl: string | null; readonly overview: string | null; }
// Photo results carry no query.
export interface MovieSearchResult { readonly query?: string; readonly movies: readonly MovieSearchCandidate[]; }

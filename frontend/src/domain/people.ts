export { normalizeQuery } from './search';
export interface PersonSummary { readonly provider: 'tmdb'; readonly providerId: number; readonly name: string; readonly knownForDepartment: string | null; readonly profileImageUrl: string | null; readonly knownFor: readonly string[]; }
export interface SearchResult { readonly query: string; readonly people: readonly PersonSummary[]; }

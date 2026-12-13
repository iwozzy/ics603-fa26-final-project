import { InvalidQuery } from './errors';
export const MAX_MOVIE_QUERY_LENGTH = 2000;
// A trimmed movie query longer than this many code points is a pasted note (backend mirrors this).
export const NOTE_QUERY_THRESHOLD = 30;
export function normalizeQuery(raw: string): string { const query = raw.trim(); if (Array.from(query).length < 1 || Array.from(query).length > 200) throw new InvalidQuery(); return query; }
export function normalizeMovieQuery(raw: string): string {
  const query = raw.trim();
  const length = Array.from(query).length;
  if (length < 1 || length > MAX_MOVIE_QUERY_LENGTH) throw new InvalidQuery();
  return query;
}
export function isNoteQuery(query: string): boolean { return Array.from(query).length > NOTE_QUERY_THRESHOLD; }
/** A paste's trimmed text when it is long enough to be a note, else null; line breaks are kept. */
export function pastedNote(text: string): string | null {
  const trimmed = text.trim();
  return isNoteQuery(trimmed) ? trimmed : null;
}

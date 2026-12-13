/** Body of GET /api/v1/profile for routed tests. */
export function profileJson(people: unknown[] = [], movies: unknown[] = []) {
  return { following: { people, limit: 50 }, watchlist: { movies, limit: 100 } };
}

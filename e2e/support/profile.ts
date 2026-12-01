/** Body of GET /api/v1/profile for routed tests. */
export function profileJson(people: unknown[] = [], movies: unknown[] = []) {
  return { following: { people, limit: 3 }, watchlist: { movies, limit: 10 } };
}

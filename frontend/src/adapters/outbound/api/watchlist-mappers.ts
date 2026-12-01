import type { ProfileSnapshot } from '../../../domain/profile';
import type { WatchlistSnapshot } from '../../../domain/watchlist';
import * as z from 'zod';
import { zProfileResponse, zWatchlistResponse } from './generated/zod.gen';
import { mapPerson } from './mappers';

function mapWatchlist(dto: z.infer<typeof zWatchlistResponse>): WatchlistSnapshot {
  return { limit: dto.limit, movies: dto.movies.map(movie => ({
    provider: movie.provider, providerId: movie.provider_id, title: movie.title,
    releaseYear: movie.release_year, posterImageUrl: movie.poster_image_url, overview: movie.overview, seen: movie.seen,
  })) };
}
export function mapWatchlistSnapshot(value: unknown): WatchlistSnapshot {
  return mapWatchlist(zWatchlistResponse.parse(value));
}
export function mapProfileSnapshot(value: unknown): ProfileSnapshot {
  const dto = zProfileResponse.parse(value);
  return {
    following: { limit: dto.following.limit, people: dto.following.people.map(mapPerson) },
    watchlist: mapWatchlist(dto.watchlist),
  };
}

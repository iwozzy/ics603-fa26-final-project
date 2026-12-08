import type { FollowingSnapshot } from './following';
import type { WatchlistSnapshot } from './watchlist';
export interface ProfileSnapshot { readonly following: FollowingSnapshot; readonly watchlist: WatchlistSnapshot; }

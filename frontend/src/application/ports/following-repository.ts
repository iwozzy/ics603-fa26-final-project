import type { FollowingSnapshot, PersonIdentity } from '../../domain/following';
export interface FollowingRepository {
  unfollow(identity: PersonIdentity, signal: AbortSignal): Promise<void>;
  follow(identity: PersonIdentity, signal: AbortSignal): Promise<FollowingSnapshot>;
}

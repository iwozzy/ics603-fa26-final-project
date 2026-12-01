import type { ProfileSnapshot } from '../../domain/profile';
export interface ProfileRepository {
  get(signal: AbortSignal): Promise<ProfileSnapshot>;
}

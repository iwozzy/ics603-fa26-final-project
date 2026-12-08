import type { GuestSessionRepository } from '../../../application/ports/guest-session-repository';
import type { ProfileRepository } from '../../../application/ports/profile-repository';
import { ProfileFailed } from '../../../domain/errors';
import type { ProfileSnapshot } from '../../../domain/profile';
import { withDeadline } from './transport';
import { mapProfileSnapshot } from './watchlist-mappers';

export class HttpProfileRepository implements ProfileRepository {
  constructor(private readonly fetchImpl: typeof fetch, private readonly sessions: GuestSessionRepository) {}
  async get(signal: AbortSignal): Promise<ProfileSnapshot> {
    try {
      return await withDeadline(signal, async combined => {
        await this.sessions.ensure(combined);
        if (combined.aborted) throw new ProfileFailed();
        const response = await this.fetchImpl('/api/v1/profile', { method: 'GET', cache: 'no-store', credentials: 'same-origin', signal: combined });
        if (!response.ok) throw new ProfileFailed();
        return mapProfileSnapshot(await response.json());
      });
    } catch {
      // The next ordinary read can bootstrap a missing cookie; this read does not retry.
      if (!signal.aborted) this.sessions.invalidate();
      throw new ProfileFailed();
    }
  }
}

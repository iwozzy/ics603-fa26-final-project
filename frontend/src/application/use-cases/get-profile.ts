import type { ProfileRepository } from '../ports/profile-repository';
export class GetProfile {
  constructor(private readonly repository: ProfileRepository) {}
  execute(signal: AbortSignal) { return this.repository.get(signal); }
}

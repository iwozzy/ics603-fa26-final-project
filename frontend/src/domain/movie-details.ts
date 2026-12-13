import { personKey, type PersonIdentity } from './following';

/** `id` is our people.id when the person is stored; provider identity is always there. */
export interface MovieCredit { readonly id?: number; readonly provider: 'tmdb'; readonly providerId: number; readonly name: string; readonly profileImageUrl: string | null; readonly creditType: 'cast' | 'crew'; readonly character: string | null; readonly order: number | null; readonly department: string | null; readonly job: string | null }
export interface MovieDetails { readonly id: number; readonly title: string; readonly overview: string | null; readonly posterImageUrl: string | null; readonly releaseDate: string; readonly credits: readonly MovieCredit[] }
/** One row of a tab: a person once, with every role they have in that tab. */
export interface CreditPerson { readonly key: string; readonly id?: number; readonly provider: 'tmdb'; readonly providerId: number; readonly name: string; readonly profileImageUrl: string | null; readonly roles: readonly string[] }
export type FollowedPerson = { readonly id?: number } & PersonIdentity;
type Followed = readonly FollowedPerson[];

/** Same person: equal ids when both have one, otherwise the same provider identity. */
export function isFollowed(person: { readonly id?: number } & PersonIdentity, followed: Followed): boolean {
  return followed.some(other => other.id !== undefined && person.id !== undefined
    ? other.id === person.id
    : personKey(other) === personKey(person));
}

const role = (credit: MovieCredit): string | null => credit.creditType === 'cast' ? credit.character : credit.job;

/** One person per provider identity, at their first credit's position, with roles in credit order. */
function group(credits: readonly MovieCredit[]): CreditPerson[] {
  const people = new Map<string, CreditPerson & { roles: string[] }>();
  for (const credit of credits) {
    const key = personKey(credit);
    let person = people.get(key);
    if (!person) {
      person = { key, ...(credit.id === undefined ? {} : { id: credit.id }), provider: credit.provider, providerId: credit.providerId, name: credit.name, profileImageUrl: credit.profileImageUrl, roles: [] };
      people.set(key, person);
    }
    const name = role(credit);
    if (name !== null) person.roles.push(name);
  }
  return [...people.values()];
}

/** Followed people first; each group keeps the order it had. */
function followedFirst(people: CreditPerson[], followed: Followed): CreditPerson[] {
  const first = people.filter(person => isFollowed(person, followed));
  return [...first, ...people.filter(person => !first.includes(person))];
}

/** Cast in billing order (order ascending, nulls last, otherwise stable), followed people first. */
export function castPeople(credits: readonly MovieCredit[], followed: Followed): CreditPerson[] {
  const cast = credits.filter(credit => credit.creditType === 'cast');
  const rank = (credit: MovieCredit) => credit.order ?? Number.POSITIVE_INFINITY;
  return followedFirst(group([...cast].sort((a, b) => rank(a) - rank(b))), followed);
}

/** Crew in the order the server returned it, followed people first. */
export function crewPeople(credits: readonly MovieCredit[], followed: Followed): CreditPerson[] {
  return followedFirst(group(credits.filter(credit => credit.creditType === 'crew')), followed);
}

/**
 * Add and Seen are hidden for a watchlist-only movie. A movie not saved when the
 * modal opened can only be on the timeline through a follow, so its actions show at
 * once and stay; a saved one waits for credits and needs a followed person's credit.
 */
export function actionsVisible(input: { savedAtOpen: boolean; credits: readonly MovieCredit[] | null; followed: Followed }): boolean {
  if (!input.savedAtOpen) return true;
  if (input.credits === null) return false;
  return input.credits.some(credit => isFollowed(credit, input.followed));
}

export interface MovieCredit { readonly id: number; readonly name: string; readonly profileImageUrl: string | null; readonly creditType: 'cast' | 'crew'; readonly character: string | null; readonly order: number | null; readonly department: string | null; readonly job: string | null }
export interface MovieDetails { readonly id: number; readonly title: string; readonly overview: string | null; readonly posterImageUrl: string | null; readonly releaseDate: string; readonly credits: readonly MovieCredit[] }
/** One row of a tab: a person once, with every role they have in that tab. */
export interface CreditPerson { readonly id: number; readonly name: string; readonly profileImageUrl: string | null; readonly roles: readonly string[] }
type Followed = readonly { readonly id?: number }[];

const role = (credit: MovieCredit): string | null => credit.creditType === 'cast' ? credit.character : credit.job;

/** One person per id, at their first credit's position, with roles in credit order. */
function group(credits: readonly MovieCredit[]): CreditPerson[] {
  const people = new Map<number, { id: number; name: string; profileImageUrl: string | null; roles: string[] }>();
  for (const credit of credits) {
    let person = people.get(credit.id);
    if (!person) {
      person = { id: credit.id, name: credit.name, profileImageUrl: credit.profileImageUrl, roles: [] };
      people.set(credit.id, person);
    }
    const name = role(credit);
    if (name !== null) person.roles.push(name);
  }
  return [...people.values()];
}

/** Credits of followed people, in the profile's follow order; cast roles before crew roles. */
export function followingPeople(credits: readonly MovieCredit[], followed: Followed): CreditPerson[] {
  const people: CreditPerson[] = [];
  for (const { id } of followed) {
    if (id === undefined) continue;
    const own = credits.filter(credit => credit.id === id);
    if (!own.length) continue;
    const [person] = group([...own.filter(c => c.creditType === 'cast'), ...own.filter(c => c.creditType === 'crew')]);
    people.push(person);
  }
  return people;
}

/** Cast in billing order (order ascending, nulls last, otherwise stable). */
export function castPeople(credits: readonly MovieCredit[]): CreditPerson[] {
  const cast = credits.filter(credit => credit.creditType === 'cast');
  const rank = (credit: MovieCredit) => credit.order ?? Number.POSITIVE_INFINITY;
  return group([...cast].sort((a, b) => rank(a) - rank(b)));
}

/** Crew in the order the server returned it. */
export function crewPeople(credits: readonly MovieCredit[]): CreditPerson[] {
  return group(credits.filter(credit => credit.creditType === 'crew'));
}

/**
 * Add and Seen are hidden for a watchlist-only movie. A movie not saved when the
 * modal opened can only be on the timeline through a follow, so its actions show at
 * once and stay; a saved one waits for credits and needs a followed person's credit.
 */
export function actionsVisible(input: { savedAtOpen: boolean; credits: readonly MovieCredit[] | null; followed: Followed }): boolean {
  if (!input.savedAtOpen) return true;
  if (input.credits === null) return false;
  const followed = new Set(input.followed.map(person => person.id).filter((id): id is number => id !== undefined));
  return input.credits.some(credit => followed.has(credit.id));
}

import { actionsVisible, castPeople, crewPeople, isFollowed, type MovieCredit } from './movie-details';

// A credit's provider id is 1000 + its application id, as a followed person's is below.
const cast = (id: number, character: string | null, order: number | null): MovieCredit =>
  ({ id, provider: 'tmdb', providerId: 1000 + id, name: 'Person ' + id, profileImageUrl: null, creditType: 'cast', character, order, department: 'Acting', job: null });
const crew = (id: number, job: string | null, department = 'Directing'): MovieCredit =>
  ({ id, provider: 'tmdb', providerId: 1000 + id, name: 'Person ' + id, profileImageUrl: null, creditType: 'crew', character: null, order: null, department, job });
const f = (id: number) => ({ id, provider: 'tmdb' as const, providerId: 1000 + id });
/** A followed person known only by provider identity (an optimistic follow). */
const fKey = (providerId: number) => ({ provider: 'tmdb' as const, providerId });
const providerOnly = (credit: MovieCredit): MovieCredit => { const { id: _id, ...rest } = credit; return rest; };

it('groups one person per tab with roles joined in order', () => {
  const people = crewPeople([crew(2, 'Writer', 'Writing'), crew(5, 'Editor', 'Editing'), crew(2, 'Director')], []);
  expect(people.map(p => [p.id, p.roles])).toEqual([[2, ['Writer', 'Director']], [5, ['Editor']]]);
});

it('skips null roles but keeps the person', () => {
  expect(castPeople([cast(4, null, 0)], [])).toEqual([{ key: 'tmdb:1004', id: 4, provider: 'tmdb', providerId: 1004, name: 'Person 4', profileImageUrl: null, roles: [] }]);
  expect(crewPeople([crew(4, null)], [])[0].roles).toEqual([]);
});

it('CAST sorts by order with nulls last', () => {
  const people = castPeople([cast(1, 'A', null), cast(2, 'B', 2), cast(3, 'C', 0), cast(4, 'D', null), crew(5, 'Director')], []);
  expect(people.map(p => p.id)).toEqual([3, 2, 1, 4]);
});

it('CREW keeps server order', () => {
  expect(crewPeople([cast(1, 'A', 0), crew(9, 'Writer'), crew(3, 'Director'), crew(6, 'Editor')], []).map(p => p.id)).toEqual([9, 3, 6]);
});

it('shows actions at once for a movie unsaved at open', () => expect(actionsVisible({ savedAtOpen: false, credits: null, followed: [] })).toBe(true));

it('keeps actions for a movie unsaved at open', () => {
  for (const credits of [null, [], [cast(1, 'A', 0)]]) expect(actionsVisible({ savedAtOpen: false, credits, followed: [] })).toBe(true);
});

it('hides actions for a saved movie until credits load', () => expect(actionsVisible({ savedAtOpen: true, credits: null, followed: [f(1)] })).toBe(false));

it('hides actions for a watchlist-only movie', () => {
  expect(actionsVisible({ savedAtOpen: true, credits: [cast(1, 'A', 0)], followed: [f(2), fKey(9999)] })).toBe(false);
  expect(actionsVisible({ savedAtOpen: true, credits: [], followed: [f(2)] })).toBe(false);
});

it('shows actions for a saved movie with a followed credit', () => {
  expect(actionsVisible({ savedAtOpen: true, credits: [cast(1, 'A', 0), crew(2, 'Director')], followed: [f(2)] })).toBe(true);
});

it('isFollowed matches by id when both have one', () => {
  expect(isFollowed({ id: 17, provider: 'tmdb', providerId: 287 }, [f(9), { id: 17, provider: 'tmdb', providerId: 287 }])).toBe(true);
});

it('isFollowed does not match different ids even with the same provider key', () => {
  expect(isFollowed({ id: 17, provider: 'tmdb', providerId: 287 }, [{ id: 18, provider: 'tmdb', providerId: 287 }])).toBe(false);
});

it('isFollowed matches by provider key when the credit has no id', () => {
  expect(isFollowed({ provider: 'tmdb', providerId: 287 }, [{ id: 17, provider: 'tmdb', providerId: 287 }])).toBe(true);
  expect(isFollowed({ provider: 'tmdb', providerId: 287 }, [{ id: 17, provider: 'tmdb', providerId: 288 }])).toBe(false);
});

it('isFollowed matches by provider key when the followed person has no id yet', () => {
  expect(isFollowed({ id: 17, provider: 'tmdb', providerId: 287 }, [{ provider: 'tmdb', providerId: 287 }])).toBe(true);
});

it('castPeople groups a person without an id by provider key', () => {
  const credits = [cast(1, 'A', 0), cast(1, 'B', 1)].map(c => ({ ...providerOnly(c), providerId: 287 }));
  const people = castPeople(credits, []);
  expect(people).toHaveLength(1);
  expect(people[0]).toMatchObject({ key: 'tmdb:287', roles: ['A', 'B'] });
  expect(people[0].id).toBeUndefined();
});

it('actionsVisible sees a follow through a provider-only credit', () => {
  expect(actionsVisible({ savedAtOpen: true, credits: [providerOnly(cast(1, 'A', 0))], followed: [f(1)] })).toBe(true);
  expect(actionsVisible({ savedAtOpen: true, credits: [providerOnly(cast(1, 'A', 0))], followed: [f(2)] })).toBe(false);
});

it('castPeople puts followed people first and keeps billing order within each group', () => {
  const credits = [cast(1, 'A', 3), cast(2, 'B', 0), cast(3, 'C', null), cast(4, 'D', 1), cast(5, 'E', 2)];
  expect(castPeople(credits, [f(3), f(5), fKey(1001)]).map(p => p.id)).toEqual([5, 1, 3, 2, 4]);
  expect(castPeople(credits, []).map(p => p.id)).toEqual([2, 4, 5, 1, 3]);
});

it('crewPeople puts followed people first and keeps server order within each group', () => {
  const credits = [crew(9, 'Writer'), crew(3, 'Director'), crew(6, 'Editor'), crew(3, 'Producer'), crew(7, 'Composer')];
  expect(crewPeople(credits, [f(7), f(3)]).map(p => [p.id, p.roles])).toEqual([[3, ['Director', 'Producer']], [7, ['Composer']], [9, ['Writer']], [6, ['Editor']]]);
});

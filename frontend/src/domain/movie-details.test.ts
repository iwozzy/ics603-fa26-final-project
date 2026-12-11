import { actionsVisible, castPeople, crewPeople, followingPeople, type MovieCredit } from './movie-details';

const cast = (id: number, character: string | null, order: number | null): MovieCredit =>
  ({ id, name: 'Person ' + id, profileImageUrl: null, creditType: 'cast', character, order, department: 'Acting', job: null });
const crew = (id: number, job: string | null, department = 'Directing'): MovieCredit =>
  ({ id, name: 'Person ' + id, profileImageUrl: null, creditType: 'crew', character: null, order: null, department, job });

it('FOLLOWING keeps followed order and excludes unfollowed people', () => {
  const credits = [cast(1, 'A', 0), cast(2, 'B', 1), cast(3, 'C', 2)];
  expect(followingPeople(credits, [{ id: 3 }, { id: 1 }, { id: 9 }, {}]).map(p => p.id)).toEqual([3, 1]);
});

it('groups one person per tab with roles joined in order', () => {
  const people = crewPeople([crew(2, 'Writer', 'Writing'), crew(5, 'Editor', 'Editing'), crew(2, 'Director')]);
  expect(people.map(p => [p.id, p.roles])).toEqual([[2, ['Writer', 'Director']], [5, ['Editor']]]);
});

it('FOLLOWING lists cast roles before crew roles', () => {
  const credits = [cast(7, 'Ladybug', 0), crew(7, 'Producer', 'Production')];
  const reordered = [crew(7, 'Producer', 'Production'), cast(7, 'Ladybug', 0)];
  expect(followingPeople(credits, [{ id: 7 }])[0].roles).toEqual(['Ladybug', 'Producer']);
  expect(followingPeople(reordered, [{ id: 7 }])[0].roles).toEqual(['Ladybug', 'Producer']);
});

it('skips null roles but keeps the person', () => {
  expect(castPeople([cast(4, null, 0)])).toEqual([{ id: 4, name: 'Person 4', profileImageUrl: null, roles: [] }]);
  expect(followingPeople([crew(4, null)], [{ id: 4 }])[0].roles).toEqual([]);
});

it('CAST sorts by order with nulls last', () => {
  const people = castPeople([cast(1, 'A', null), cast(2, 'B', 2), cast(3, 'C', 0), cast(4, 'D', null), crew(5, 'Director')]);
  expect(people.map(p => p.id)).toEqual([3, 2, 1, 4]);
});

it('CREW keeps server order', () => {
  expect(crewPeople([cast(1, 'A', 0), crew(9, 'Writer'), crew(3, 'Director'), crew(6, 'Editor')]).map(p => p.id)).toEqual([9, 3, 6]);
});

it('shows actions at once for a movie unsaved at open', () => expect(actionsVisible({ savedAtOpen: false, credits: null, followed: [] })).toBe(true));

it('keeps actions for a movie unsaved at open', () => {
  for (const credits of [null, [], [cast(1, 'A', 0)]]) expect(actionsVisible({ savedAtOpen: false, credits, followed: [] })).toBe(true);
});

it('hides actions for a saved movie until credits load', () => expect(actionsVisible({ savedAtOpen: true, credits: null, followed: [{ id: 1 }] })).toBe(false));

it('hides actions for a watchlist-only movie', () => {
  expect(actionsVisible({ savedAtOpen: true, credits: [cast(1, 'A', 0)], followed: [{ id: 2 }, {}] })).toBe(false);
  expect(actionsVisible({ savedAtOpen: true, credits: [], followed: [{ id: 2 }] })).toBe(false);
});

it('shows actions for a saved movie with a followed credit', () => {
  expect(actionsVisible({ savedAtOpen: true, credits: [cast(1, 'A', 0), crew(2, 'Director')], followed: [{ id: 2 }] })).toBe(true);
});

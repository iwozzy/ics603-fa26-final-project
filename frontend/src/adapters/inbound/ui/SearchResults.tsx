import { personKey } from '../../../domain/following';
import type { PersonSummary } from '../../../domain/people';
import { PersonActionList } from './PersonActionList';
import { useProfile } from './useProfile';
export function SearchResults({ people, resultSetKey, active = true }: { active?: boolean; people: readonly PersonSummary[]; resultSetKey: string }) {
  const { state: { following: state }, follow } = useProfile();
  const followed = new Set(state.people.map(personKey));
  return <PersonActionList active={active} people={people} resultSetKey={resultSetKey} onActivate={follow}
    actionFor={person => followed.has(personKey(person)) ? 'following' : state.canFollow ? 'follow' : 'hidden'}
    rowIdFor={(_person, position) => resultSetKey + ':' + position} testIdFor={(_person, position) => 'search-result-' + position} />;
}

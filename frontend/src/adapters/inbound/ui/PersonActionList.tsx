import type { PersonSummary } from '../../../domain/people';
import { PersonRow } from './PersonRow';
import { RevealActionList } from './RevealActionList';
import type { RevealAction } from './RevealActionRow';

export type PersonAction = 'follow' | 'following' | 'unfollow' | 'hidden';

interface Props {
  active?: boolean;
  selectionMode?: 'results' | 'membership';
  people: readonly PersonSummary[];
  resultSetKey: string;
  actionFor(person: PersonSummary): PersonAction;
  onActivate(person: PersonSummary): void;
  rowIdFor(person: PersonSummary, position: number): string;
  testIdFor(person: PersonSummary, position: number): string;
}
export function PersonActionList({ people, actionFor, onActivate, ...props }: Props) {
  const actionsFor = (person: PersonSummary): readonly RevealAction[] => {
    switch (actionFor(person)) {
      case 'follow': return [{ kind: 'button', label: 'Follow +', tone: 'primary', onActivate: () => onActivate(person) }];
      case 'unfollow': return [{ kind: 'button', label: 'Unfollow', tone: 'secondary', onActivate: () => onActivate(person) }];
      case 'following': return [{ kind: 'status', label: 'Following' }];
      case 'hidden': return [];
    }
  };
  return <RevealActionList {...props} items={people} actionsFor={actionsFor}
    renderContent={(person, group) => <PersonRow person={person} action={group} />}
    restoreFocusAfter={person => actionFor(person) === 'unfollow'} />;
}

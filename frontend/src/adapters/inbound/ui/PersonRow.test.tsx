import { render, screen } from '@testing-library/react-native';
import { StyleSheet } from 'react-native';
import { person } from '../../../test-utils/fakes/following';
import { PersonRow } from './PersonRow';
import { light } from './theme';
import { type } from './typography';

test('a person row has a serif name, Inter meta and a divider below', async () => {
  const someone = { ...person(1), name: 'Ann Lee', knownForDepartment: 'Acting', knownFor: ['A'] };
  await render(<PersonRow person={someone} />);
  const name = screen.getByText('Ann Lee');
  expect(StyleSheet.flatten(name.props.style)).toMatchObject({ ...type.rowTitle, color: light.text });
  expect(StyleSheet.flatten(screen.getByText('Acting · A').props.style)).toMatchObject({ ...type.rowMeta, color: light.muted });
  expect(StyleSheet.flatten(name.parent!.parent!.props.style)).toMatchObject({ borderBottomWidth: 1, borderBottomColor: light.divider });
});

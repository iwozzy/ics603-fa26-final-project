import { render, screen } from '@testing-library/react-native';
import type { CreditPerson } from '../../../domain/movie-details';
import { StyleSheet } from 'react-native';
import { CREDIT_ROW_HEIGHT, CreditRow } from './CreditRow';
import { light } from './theme';
import { fonts, type } from './typography';

const person: CreditPerson = { key: 'p1', provider: 'tmdb', providerId: 1, name: 'Brad Pitt', profileImageUrl: null, roles: ['Ladybug'] };

test('a credit row counts its 1px divider in its height', () => {
  expect(CREDIT_ROW_HEIGHT).toBe(64 + 20 + 1);
});

test('a credit row has a serif name, muted roles and a divider below', async () => {
  await render(<CreditRow person={person} />);
  expect(StyleSheet.flatten(screen.getByTestId('credit-row-p1').props.style)).toMatchObject({ borderBottomWidth: 1, borderBottomColor: light.divider });
  expect(StyleSheet.flatten(screen.getByText('Brad Pitt').props.style)).toMatchObject({ ...type.creditName, color: light.text });
  expect(StyleSheet.flatten(screen.getByText('Ladybug').props.style)).toMatchObject({ ...type.creditRoles, color: light.muted });
  expect(StyleSheet.flatten(screen.getByText('Brad Pitt').props.style).fontFamily).toBe(fonts.serif);
});

import { render, screen } from '@testing-library/react-native';
import { StyleSheet } from 'react-native';
import { SelectionMark } from './SelectionMark';
import { light } from './theme';

test('a short rounded gold line, centred below', async () => {
  await render(<SelectionMark width={22} placement="below" />);
  const mark = screen.getByTestId('selection-mark', { includeHiddenElements: true });
  expect(mark.props['aria-hidden']).toBe(true);
  expect(StyleSheet.flatten(mark.props.style)).toMatchObject({ width: 22, height: 2, borderRadius: 1, backgroundColor: light.accent, position: 'absolute', bottom: 0, left: '50%', marginLeft: -11 });
});

test('a dash to the left, centred vertically', async () => {
  await render(<SelectionMark width={12} placement="left" />);
  expect(StyleSheet.flatten(screen.getByTestId('selection-mark', { includeHiddenElements: true }).props.style)).toMatchObject({ width: 12, left: 0, top: '50%', marginTop: -1 });
});

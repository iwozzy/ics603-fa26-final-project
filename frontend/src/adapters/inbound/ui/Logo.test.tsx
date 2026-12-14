import { render, screen, within } from '@testing-library/react-native';
import { StyleSheet } from 'react-native';
import { Logo } from './Logo';
import { light } from './theme';
import { fonts } from './typography';

test.each([false, true])('the wordmark is read once, with a hidden gold copy for the accent (narrow: %s)', async narrow => {
  await render(<Logo narrow={narrow} />);
  expect(screen.getAllByText('Lumière', { includeHiddenElements: false })).toHaveLength(1);
  const accent = screen.getByTestId('logo-accent', { includeHiddenElements: true });
  expect(accent.props['aria-hidden']).toBe(true);
  expect(accent.props.accessibilityElementsHidden).toBe(true);
  expect(accent.props.importantForAccessibility).toBe('no-hide-descendants');
  expect(StyleSheet.flatten(accent.props.style)).toMatchObject({ overflow: 'hidden', position: 'absolute' });
  const gold = within(accent).getByText('Lumière', { includeHiddenElements: true });
  expect(StyleSheet.flatten(gold.props.style)).toMatchObject({ color: light.accent, fontFamily: fonts.serifItalic });
});

test('the ink word is in text colour and the italic serif at both sizes', async () => {
  await render(<Logo narrow={false} />);
  expect(StyleSheet.flatten(screen.getByText('Lumière').props.style)).toMatchObject({ color: light.text, fontFamily: fonts.serifItalic, fontSize: 42 });
  await render(<Logo narrow />);
  expect(StyleSheet.flatten(screen.getByText('Lumière').props.style)).toMatchObject({ fontSize: 28 });
});

test('the clip box scales with the font size', async () => {
  await render(<Logo narrow={false} />);
  const wide = StyleSheet.flatten(screen.getByTestId('logo-accent', { includeHiddenElements: true }).props.style);
  await render(<Logo narrow />);
  const narrow = StyleSheet.flatten(screen.getByTestId('logo-accent', { includeHiddenElements: true }).props.style);
  expect((wide.left as number) / 42).toBeCloseTo((narrow.left as number) / 28, 5);
  expect((wide.width as number) / 42).toBeCloseTo((narrow.width as number) / 28, 5);
});

test('the logo is one tappable target, since its text appears twice in the DOM', async () => {
  await render(<Logo narrow={false} />);
  expect(screen.getByTestId('logo')).toBeTruthy();
});

test('the gold copy sits in a box as wide as the word, so the web never squeezes it into the clip', async () => {
  await render(<Logo narrow={false} />);
  const gold = within(screen.getByTestId('logo-accent', { includeHiddenElements: true })).getByText('Lumière', { includeHiddenElements: true });
  expect(gold.props.numberOfLines).toBeUndefined();
  const box = StyleSheet.flatten(gold.parent!.props.style);
  expect(box).toMatchObject({ position: 'absolute' });
  expect(box.width as number).toBeGreaterThanOrEqual(5 * 42);
});

test('the wordmark ignores the OS text size, so the clip box stays on the accent on native', async () => {
  await render(<Logo narrow={false} />);
  for (const word of screen.getAllByText('Lumière', { includeHiddenElements: true })) expect(word.props.allowFontScaling).toBe(false);
});

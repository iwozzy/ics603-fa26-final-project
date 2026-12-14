import { render, renderHook, screen } from '@testing-library/react-native';
import { StyleSheet } from 'react-native';
import { accessibleName, PillLabel, usePillStyles } from './Pill';
import { light } from './theme';
import { fonts } from './typography';

test('done states and statuses are named with a trailing check; the rest keep their label', () => {
  expect(accessibleName('Seen', 'done')).toBe('Seen ✓');
  expect(accessibleName('Following', 'status')).toBe('Following ✓');
  expect(accessibleName('Seen?', 'primary')).toBe('Seen?');
  expect(accessibleName('Remove', 'secondary')).toBe('Remove');
});

test.each(['status', 'done'] as const)('a %s label ends with a gold check', async tone => {
  await render(<PillLabel label="Added" tone={tone} />);
  expect(screen.getByText('Added ✓')).toBeTruthy();
  expect(StyleSheet.flatten(screen.getByText('✓', { exact: false, normalizer: text => text.trim() }).props.style)).toMatchObject({ color: light.accent });
});

test('primary and secondary labels carry no check', async () => {
  await render(<PillLabel label="Add +" tone="primary" />);
  expect(screen.queryByText(/✓/)).toBeNull();
});

test('pill styles: filled ink for the main action, outlined for the rest, plain text for statuses, 44px hit area', async () => {
  const { result } = await renderHook(() => usePillStyles());
  const styles = result.current;
  // A solid zero-width outline, so the browser's own ring never doubles the gold one.
  expect(styles.hit).toMatchObject({ minHeight: 44, justifyContent: 'center', outlineStyle: 'solid', outlineWidth: 0 });
  expect(StyleSheet.flatten(styles.pill('primary'))).toMatchObject({ backgroundColor: light.text, borderColor: light.text, borderWidth: 1, borderRadius: 999, paddingVertical: 7, paddingHorizontal: 15 });
  expect(StyleSheet.flatten(styles.label('primary'))).toMatchObject({ color: light.background, fontFamily: fonts.sansMedium, fontSize: 13 });
  for (const tone of ['secondary', 'done'] as const) {
    expect(StyleSheet.flatten(styles.pill(tone))).toMatchObject({ backgroundColor: 'transparent', borderColor: light.text, borderWidth: 1 });
    expect(StyleSheet.flatten(styles.label(tone))).toMatchObject({ color: light.text });
  }
  expect(styles.status.borderWidth).toBeUndefined();
  expect(StyleSheet.flatten(styles.statusLabel)).toMatchObject({ color: light.muted, fontFamily: fonts.sansMedium });
  expect(StyleSheet.flatten(styles.focused)).toMatchObject({ borderColor: light.focus, borderWidth: 2 });
  expect(StyleSheet.flatten(styles.statusFocused)).toMatchObject({ outlineColor: light.focus, outlineWidth: 2, outlineStyle: 'solid', borderRadius: 999 });
});

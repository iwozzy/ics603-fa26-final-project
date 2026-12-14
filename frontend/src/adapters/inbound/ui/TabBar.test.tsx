import { fireEvent, render, screen, within } from '@testing-library/react-native';
import { Platform, StyleSheet } from 'react-native';
import { TabBar } from './TabBar';
import { light } from './theme';
import { fonts } from './typography';

type Key = 'following' | 'cast' | 'crew';
const tabs = [{ key: 'following', label: 'FOLLOWING' }, { key: 'cast', label: 'CAST' }, { key: 'crew', label: 'CREW' }] as const;
const renderBar = (selected: Key, onSelect = jest.fn()) =>
  render(<TabBar<Key> tabs={tabs} selected={selected} onSelect={onSelect} label="Movie people" idPrefix="movie-details" size="compact" />);

afterEach(() => { jest.restoreAllMocks(); });

it('marks only the selected tab aria-selected and tabbable', async () => {
  await renderBar('cast');
  expect(screen.getAllByRole('tab')).toHaveLength(3);
  for (const { key, label } of tabs) {
    const tab = screen.getByRole('tab', { name: label });
    if (key === 'cast') expect(tab).toBeSelected(); else expect(tab).not.toBeSelected();
    expect(tab.props.tabIndex).toBe(key === 'cast' ? 0 : -1);
    expect(tab.props['aria-controls']).toBe('movie-details-panel-' + key);
    expect(tab.props.nativeID).toBe('movie-details-tab-' + key);
  }
  expect(screen.getByLabelText('Movie people').props.accessibilityRole).toBe('tablist');
});

it('selects a tab on press', async () => {
  const select = jest.fn();
  await renderBar('following', select);
  await fireEvent.press(screen.getByRole('tab', { name: 'CREW' }));
  expect(select).toHaveBeenCalledWith('crew');
});

it.each<[Key, string, Key]>([
  ['following', 'ArrowRight', 'cast'],
  ['cast', 'ArrowRight', 'crew'],
  ['crew', 'ArrowRight', 'following'],
  ['cast', 'ArrowLeft', 'following'],
  ['following', 'ArrowLeft', 'crew'],
  ['cast', 'Home', 'following'],
  ['following', 'End', 'crew'],
])('cycles three tabs with ArrowRight/ArrowLeft and jumps with Home/End: from %s, %s selects %s', async (from, key, expected) => {
  jest.replaceProperty(Platform, 'OS', 'web');
  const select = jest.fn();
  await renderBar(from, select);
  const preventDefault = jest.fn();
  await fireEvent(screen.getByRole('tab', { name: 'CAST' }), 'keyDown', { key, preventDefault });
  expect(select).toHaveBeenCalledWith(expected);
  expect(preventDefault).toHaveBeenCalled();
});

it('ignores other keys', async () => {
  jest.replaceProperty(Platform, 'OS', 'web');
  const select = jest.fn();
  await renderBar('cast', select);
  await fireEvent(screen.getByRole('tab', { name: 'CAST' }), 'keyDown', { key: 'a', preventDefault: jest.fn() });
  expect(select).not.toHaveBeenCalled();
});

const flat = (element: { props: { style?: unknown } }) => StyleSheet.flatten(element.props.style as never);
const markIn = (name: string) => within(screen.getByRole('tab', { name })).queryByTestId('selection-mark', { includeHiddenElements: true });
type Big = 'saved' | 'seen';
const bigTabs = [{ key: 'saved', label: 'Saved' }, { key: 'seen', label: 'Seen' }] as const;

it('large tabs: a 22px gold line under the selected serif label only, and no underline', async () => {
  await render(<TabBar<Big> tabs={bigTabs} selected="saved" onSelect={jest.fn()} label="Watchlist" idPrefix="w" size="large" />);
  expect(flat(markIn('Saved')!)).toMatchObject({ width: 22, backgroundColor: light.accent });
  expect(markIn('Seen')).toBeNull();
  expect(flat(screen.getByText('Saved'))).toMatchObject({ fontFamily: fonts.serif, color: light.heading });
  expect(flat(screen.getByText('Seen'))).toMatchObject({ fontFamily: fonts.serif, color: light.muted });
  for (const tab of screen.getAllByRole('tab')) {
    expect(flat(tab).borderBottomWidth).toBeUndefined();
    expect(flat(tab).minHeight).toBeGreaterThanOrEqual(44);
    expect(flat(tab)).toMatchObject({ outlineStyle: 'solid', outlineWidth: 0 });
  }
  expect(flat(screen.getByText('Saved')).fontWeight).toBeUndefined();
});

it('compact tabs: a 16px line under the selected medium uppercase label', async () => {
  await renderBar('cast');
  expect(flat(markIn('CAST')!)).toMatchObject({ width: 16 });
  expect(markIn('CREW')).toBeNull();
  expect(flat(screen.getByText('CAST'))).toMatchObject({ fontFamily: fonts.sansMedium, textTransform: 'uppercase', color: light.heading });
  expect(flat(screen.getByText('CREW'))).toMatchObject({ fontFamily: fonts.sans, color: light.muted });
  for (const tab of screen.getAllByRole('tab')) expect(flat(tab).minHeight).toBeGreaterThanOrEqual(44);
});

it('a keyboard-focused tab shows a gold outline', async () => {
  await renderBar('cast');
  const tab = screen.getByRole('tab', { name: 'CREW' });
  await fireEvent(tab, 'focus');
  expect(flat(screen.getByRole('tab', { name: 'CREW' }))).toMatchObject({ outlineColor: light.focus, outlineWidth: 2, outlineStyle: 'solid' });
});

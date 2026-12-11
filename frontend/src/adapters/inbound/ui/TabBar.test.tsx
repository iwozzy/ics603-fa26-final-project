import { fireEvent, render, screen } from '@testing-library/react-native';
import { Platform } from 'react-native';
import { TabBar } from './TabBar';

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

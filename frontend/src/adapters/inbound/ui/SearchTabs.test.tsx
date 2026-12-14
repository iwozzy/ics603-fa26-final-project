import { act, fireEvent, render, screen } from '@testing-library/react-native';
import { Dimensions, Platform, StyleSheet } from 'react-native';
import { SearchTabs } from './SearchTabs';
import { type } from './typography';
test('tab roles, selected state, associations and roving stop', async () => {
  const select = jest.fn();
  await render(<SearchTabs selected="people" onSelect={select} />);
  expect(screen.getAllByRole('tab')).toHaveLength(2);
  const people = screen.getByRole('tab', { name: 'Cast & Crew' });
  const movies = screen.getByRole('tab', { name: 'Movies' });
  expect(people).toBeSelected(); expect(movies).not.toBeSelected();
  expect(people.props.tabIndex).toBe(0); expect(movies.props.tabIndex).toBe(-1);
  expect(movies.props['aria-controls']).toBe('search-panel-movies');
  await fireEvent.press(movies); expect(select).toHaveBeenCalledWith('movies');
});
test.each([['ArrowRight', 'movies'], ['ArrowLeft', 'movies'], ['End', 'movies'], ['Home', 'people']])('web key %s selects %s', async (key, expected) => {
  jest.replaceProperty(Platform, 'OS', 'web');
  const select = jest.fn();
  try {
    await render(<SearchTabs selected="people" onSelect={select} />);
    const preventDefault = jest.fn();
    await fireEvent(screen.getByRole('tab', { name: 'Cast & Crew' }), 'keyDown', { key, preventDefault });
    expect(select).toHaveBeenCalledWith(expected); expect(preventDefault).toHaveBeenCalled();
  } finally { jest.restoreAllMocks(); }
});
test.each([[320, type.tabLargeNarrow], [1024, type.tabLarge]])('at %i px the serif tabs use the matching size', async (width, size) => {
  const window = Dimensions.get('window');
  const screenSize = Dimensions.get('screen');
  try {
    await act(() => Dimensions.set({ window: { ...window, width }, screen: { ...screenSize, width } }));
    await render(<SearchTabs selected="people" onSelect={jest.fn()} />);
    expect(StyleSheet.flatten(screen.getByText('Movies').props.style)).toMatchObject(size);
  } finally {
    await act(() => Dimensions.set({ window, screen: screenSize }));
  }
});

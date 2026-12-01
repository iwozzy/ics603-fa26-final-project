import { fireEvent, render, screen } from '@testing-library/react-native';
import { Platform } from 'react-native';
import { SearchTabs } from './SearchTabs';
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

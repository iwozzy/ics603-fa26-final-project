import { act, fireEvent, screen } from '@testing-library/react-native';
import { DeferredMovieRepository, movieResult } from '../../../test-utils/fakes/movie-search';
import { renderMovieSearch } from '../../../test-utils/renderMovieSearch';
import SearchMoviesScreen from './SearchMoviesScreen';

test('movie copy, explicit submission, composition and loading action', async () => {
  const repository = new DeferredMovieRepository();
  await renderMovieSearch(<SearchMoviesScreen />, repository);
  expect(screen.getByText('Example searches:')).toBeTruthy();
  expect(screen.getByText('Type a movie title')).toBeTruthy();
  expect(screen.queryByText(/Add|Seen|Attach photo|movie list note|Play|Details/)).toBeNull();
  const input = screen.getByLabelText('Search movies');
  expect(input.props.placeholder).toBe('Search for movie titles');
  await fireEvent.changeText(input, 'A');
  expect(repository.calls).toHaveLength(0);
  for (const nativeEvent of [{ isComposing: true }, { keyCode: 229 }]) await fireEvent(input, 'submitEditing', { nativeEvent });
  expect(repository.calls).toHaveLength(0);
  await fireEvent(input, 'submitEditing', { nativeEvent: {} });
  expect(repository.calls).toHaveLength(1);
  expect(screen.getByRole('button', { name: 'Search' })).toBeDisabled();
  expect(screen.getByText('Example searches:')).toBeTruthy();
  await fireEvent.changeText(input, 'B');
  expect(screen.getByRole('button', { name: 'Search' })).not.toBeDisabled();
  await fireEvent.press(screen.getByRole('button', { name: 'Search' }));
  await act(() => repository.calls[1].resolve(movieResult('B')));
  await act(() => repository.calls[0].resolve(movieResult('A')));
  expect(screen.getByText('B')).toBeTruthy();
  expect(screen.queryByText('A')).toBeNull();
  await fireEvent.changeText(input, 'Edit');
  expect(screen.getByText('B')).toBeTruthy();
});
test.each(['empty', 'error'])('movie %s is silent and blank', async kind => {
  const repository = new DeferredMovieRepository();
  await renderMovieSearch(<SearchMoviesScreen />, repository);
  await fireEvent.changeText(screen.getByLabelText('Search movies'), 'A');
  await fireEvent.press(screen.getByRole('button', { name: 'Search' }));
  await act(() => kind === 'empty' ? repository.calls[0].resolve({ query: 'A', movies: [] }) : repository.calls[0].reject(new Error('failure')));
  expect(screen.queryByText('Example searches:')).toBeNull();
  expect(screen.queryByText(/error|no results|try again/i)).toBeNull();
  expect(screen.getByRole('button', { name: 'Search' })).not.toBeBusy();
});

jest.mock('expo-router', () => ({ useFocusEffect: (effect: () => void) => { const React = jest.requireActual<typeof import('react')>('react'); React.useEffect(effect, [effect]); } }));

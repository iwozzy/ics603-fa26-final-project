import { act, fireEvent, render, screen } from '@testing-library/react-native';
import { DeferredRepository, result } from '../../../test-utils/fakes/people-search';
import { DeferredMovieRepository, movieResult } from '../../../test-utils/fakes/movie-search';
import { portsWrapper } from '../../../test-utils/renderWithPorts';
import { moviePortsWrapper } from '../../../test-utils/renderMovieSearch';
import SearchScreen from './SearchScreen';

async function setup() {
  const people = new DeferredRepository();
  const movies = new DeferredMovieRepository();
  const People = portsWrapper(people), Movies = moviePortsWrapper(movies);
  const view = await render(<People><Movies><SearchScreen /></Movies></People>);
  return { people, movies, ...view };
}
test('test_search_tabs_retain_independent_completed_and_pending_state', async () => {
  const h = await setup();
  expect(screen.getByRole('tab', { name: 'Cast & Crew' })).toBeSelected();
  expect(screen.queryByLabelText('Search movies')).toBeNull();
  await fireEvent.changeText(screen.getByLabelText('Search people'), 'People');
  await fireEvent.press(screen.getByRole('button', { name: 'Search' }));
  await fireEvent.press(screen.getByRole('tab', { name: 'Movies' }));
  await act(() => h.people.calls[0].resolve(result('People')));
  expect(screen.queryByText('People')).toBeNull();
  await fireEvent.changeText(screen.getByLabelText('Search movies'), 'Movie');
  await fireEvent.press(screen.getByRole('button', { name: 'Search' }));
  await fireEvent.press(screen.getByRole('tab', { name: 'Cast & Crew' }));
  expect(screen.getByText('People')).toBeTruthy();
  await act(() => h.movies.calls[0].resolve(movieResult('Movie')));
  await fireEvent.press(screen.getByRole('tab', { name: 'Movies' }));
  expect(screen.getByText('Movie')).toBeTruthy();
  expect(screen.getByLabelText('Search movies').props.value).toBe('Movie');
  expect(h.people.calls).toHaveLength(1); expect(h.movies.calls).toHaveLength(1);
});
test('test_clear_one_search_leaves_the_other_unchanged', async () => {
  const h = await setup();
  await fireEvent.changeText(screen.getByLabelText('Search people'), 'People draft');
  await fireEvent.press(screen.getByRole('tab', { name: 'Movies' }));
  await fireEvent.changeText(screen.getByLabelText('Search movies'), 'Movie');
  await fireEvent.press(screen.getByRole('button', { name: 'Search' }));
  await act(() => h.movies.calls[0].resolve(movieResult('Movie')));
  await fireEvent.changeText(screen.getByLabelText('Search movies'), '');
  await fireEvent.press(screen.getByRole('tab', { name: 'Cast & Crew' }));
  expect(screen.getByLabelText('Search people').props.value).toBe('People draft');
});
test('test_search_unmount_aborts_both_pending_requests', async () => {
  const h = await setup();
  await fireEvent.changeText(screen.getByLabelText('Search people'), 'People');
  await fireEvent.press(screen.getByRole('button', { name: 'Search' }));
  await fireEvent.press(screen.getByRole('tab', { name: 'Movies' }));
  await fireEvent.changeText(screen.getByLabelText('Search movies'), 'Movie');
  await fireEvent.press(screen.getByRole('button', { name: 'Search' }));
  await h.unmount();
  expect(h.people.calls[0].signal.aborted).toBe(true); expect(h.movies.calls[0].signal.aborted).toBe(true);
});
jest.mock('expo-router', () => ({ useFocusEffect: (effect: () => void) => { const React = jest.requireActual<typeof import('react')>('react'); React.useEffect(effect, [effect]); } }));

import { act, fireEvent, render, screen } from '@testing-library/react-native';
import { light } from './theme';
import { type } from './typography';
import { StyleSheet, TextInput } from 'react-native';
import { DeferredRepository, result } from '../../../test-utils/fakes/people-search';
import { renderWithPorts } from '../../../test-utils/renderWithPorts';
import SearchPeopleScreen from './SearchPeopleScreen';
import { PersonRow } from './PersonRow';
import { ProfileContext } from './ProfileContext';
import { PeopleSearchContext } from './PeopleSearchContext';
import { SearchPeople } from '../../../application/use-cases/search-people';
import { DeferredFollowing, profileStoreFor, snapshot } from '../../../test-utils/fakes/following';
const placeholder = 'Search for actors, directors, or creative team to follow';
let mockFocused = true;
beforeEach(() => { mockFocused = true; });

test.each(['completed', 'pending'])('a %s search survives leaving and returning without another request', async phase => {
  const repository = new DeferredRepository();
  const view = await renderWithPorts(<SearchPeopleScreen />, repository);
  await fireEvent.changeText(screen.getByPlaceholderText(placeholder), 'Tom');
  await fireEvent.press(screen.getByRole('button', { name: 'Search' }));
  if (phase === 'completed') await act(() => repository.calls[0].resolve(result('Tom')));
  await fireEvent.changeText(screen.getByPlaceholderText(placeholder), 'Tom revised');

  mockFocused = false;
  await view.rerender(<SearchPeopleScreen />);
  if (phase === 'pending') await act(() => repository.calls[0].resolve(result('Tom')));
  mockFocused = true;
  await view.rerender(<SearchPeopleScreen />);

  expect(screen.getByPlaceholderText(placeholder).props.value).toBe('Tom revised');
  expect(screen.getByText('Tom')).toBeTruthy();
  expect(repository.calls).toHaveLength(1);
  expect(repository.calls[0].signal.aborted).toBe(false);
});

test('entering and returning to Search uses local follows without another list request', async () => {
  const following = new DeferredFollowing();
  const store = profileStoreFor(following);
  store.start();
  following.profileCalls[0].resolve(snapshot(4139));
  await act(async () => { await store.refresh(); });
  const repository = new DeferredRepository();
  const searchPeople = new SearchPeople(repository);
  const content = <PeopleSearchContext.Provider value={{ searchPeople }}><ProfileContext.Provider value={store}><SearchPeopleScreen /></ProfileContext.Provider></PeopleSearchContext.Provider>;
  try {
    for (let entry = 0; entry < 2; entry++) {
      const view = await render(content);
      try {
        await fireEvent.changeText(screen.getByPlaceholderText(placeholder), 'Tom');
        await fireEvent.press(screen.getByRole('button', { name: 'Search' }));
        await act(() => repository.calls[entry].resolve(result('Tom')));
        expect(screen.getByRole('status')).toBeTruthy();
        expect(following.profileCalls).toHaveLength(1);
      } finally { await view.unmount(); }
    }
  } finally { store.stop(); }
});

// The pressable that wraps an example's text.
const exampleTarget = (label: string) => {
  let node = screen.getByText(label).parent;
  while (node && node.props.tabIndex === undefined) node = node.parent;
  return node;
};

test.each([
  ['Angelina LookingGlass (Actress)', 'Angelina LookingGlass'],
  ['Hayao Miyazaki (Director, Writer)', 'Hayao Miyazaki'],
  ['Autumn Durald Arkapaw (Cinematographer)', 'Autumn Durald Arkapaw'],
])('tapping %s searches the name only', async (label, name) => {
  const repository = new DeferredRepository();
  await renderWithPorts(<SearchPeopleScreen />, repository);
  expect(exampleTarget(label)?.props.tabIndex).toBe(-1);
  await fireEvent.press(screen.getByText(label));
  expect(repository.calls.map(call => call.query)).toEqual([name]);
  expect(screen.getByPlaceholderText(placeholder).props.value).toBe(name);
});

test('examples ignore taps while a search runs', async () => {
  const repository = new DeferredRepository();
  await renderWithPorts(<SearchPeopleScreen />, repository);
  const input = screen.getByPlaceholderText(placeholder);
  await fireEvent.changeText(input, 'A');
  await fireEvent(input, 'submitEditing', { nativeEvent: {} });
  await fireEvent.press(screen.getByText('Hayao Miyazaki (Director, Writer)'));
  expect(repository.calls).toHaveLength(1);
  expect(screen.getByPlaceholderText(placeholder).props.value).toBe('A');
});

test('wireframe copy and keyboard/pointer submission without typing dispatch', async () => {
  const repository = new DeferredRepository();
  await renderWithPorts(<SearchPeopleScreen />, repository);
  for (const text of ['Example searches:', 'Angelina LookingGlass (Actress)', 'Hayao Miyazaki (Director, Writer)', 'Autumn Durald Arkapaw (Cinematographer)']) expect(screen.queryByText(text)).not.toBeNull();
  expect(screen.queryByText('Movies')).toBeNull(); expect(screen.queryByText(/Follow/)).toBeNull();
  const input = screen.getByPlaceholderText(placeholder);
  await fireEvent.changeText(input, 'A');
  expect(repository.calls).toHaveLength(0);
  await fireEvent(input, 'submitEditing', { nativeEvent: { isComposing: true } });
  expect(repository.calls).toHaveLength(0);
  await fireEvent(input, 'submitEditing', { nativeEvent: { keyCode: 229 } });
  expect(repository.calls).toHaveLength(0);
  await fireEvent(input, 'submitEditing', { nativeEvent: {} });
  expect(repository.calls).toHaveLength(1);
  expect(screen.getByRole('button', { name: 'Search' })).toBeBusy();
  expect(screen.queryByText('Example searches:')).not.toBeNull();
  expect(input.props.editable).not.toBe(false);
  await fireEvent.changeText(input, 'B');
  expect(screen.getByRole('button', { name: 'Search' })).not.toBeDisabled();
  await fireEvent.press(screen.getByRole('button', { name: 'Search' }));
  expect(repository.calls.map(call => call.query)).toEqual(['A', 'B']);
  await act(() => repository.calls[1].resolve(result('B')));
  await act(() => repository.calls[0].resolve(result('A')));
  expect(screen.queryByText('B')).not.toBeNull(); expect(screen.queryByText('A')).toBeNull();
  await fireEvent.changeText(input, 'C');
  expect(screen.queryByText('B')).not.toBeNull();
});

test.each(['empty','error'])('completed %s leaves only heading and input', async kind => {
  const repository = new DeferredRepository(); await renderWithPorts(<SearchPeopleScreen />, repository);
  await fireEvent.changeText(screen.getByPlaceholderText(placeholder), 'A');
  await fireEvent.press(screen.getByRole('button', { name: 'Search' }));
  if (kind === 'empty') await act(() => repository.calls[0].resolve({ query: 'A', people: [] })); else await act(() => repository.calls[0].reject(new Error('failure')));
  expect(screen.queryByText('Example searches:')).toBeNull();
  expect(screen.getByRole('button', { name: 'Search' })).not.toBeBusy();
  expect(screen.queryByText(/error|no results|try again|Follow|Movies/i)).toBeNull();
});

test('row limits mixed titles and handles missing or broken images without separators', async () => {
  const repository = new DeferredRepository();
  const person = { provider: 'tmdb' as const, providerId: 4139, name: 'Tom', knownForDepartment: null, profileImageUrl: 'https://images.test/photo.jpg', knownFor: ['Movie', 'TV', 'Third', 'Fourth'] };
  await renderWithPorts(<PersonRow person={person} />, repository);
  expect(screen.queryByText('Movie, TV, Third')).not.toBeNull(); expect(screen.queryByText(/Fourth| · /)).toBeNull();
  await fireEvent(screen.getByLabelText('Tom profile'), 'error');
  expect(screen.queryByLabelText('Tom silhouette')).not.toBeNull();
});

jest.mock('expo-router', () => ({ useFocusEffect: (effect: () => void | (() => void)) => {
  const React = jest.requireActual<typeof import('react')>('react');
  const focused = mockFocused;
  React.useEffect(() => { if (focused) return effect(); }, [effect, focused]);
} }));

test('clear empties the field and restores examples', async () => {
  const repository = new DeferredRepository();
  await renderWithPorts(<SearchPeopleScreen />, repository);
  expect(screen.queryByRole('button', { name: 'Clear search' })).toBeNull();
  const input = screen.getByPlaceholderText(placeholder);
  await fireEvent.changeText(input, 'Tom');
  await fireEvent(input, 'submitEditing', { nativeEvent: {} });
  await act(() => repository.calls[0].resolve(result('Tom')));
  expect(screen.queryByText('Example searches:')).toBeNull();
  const focus = jest.spyOn(TextInput.prototype, 'focus');
  try {
    await fireEvent.press(screen.getByRole('button', { name: 'Clear search' }));
    expect(screen.getByPlaceholderText(placeholder).props.value).toBe('');
    expect(screen.getByText('Example searches:')).toBeTruthy();
    expect(focus).toHaveBeenCalled();
    expect(screen.queryByRole('button', { name: 'Clear search' })).toBeNull();
  } finally { focus.mockRestore(); }
});

test('the clear button keeps 6 px from the search icon', async () => {
  await renderWithPorts(<SearchPeopleScreen />, new DeferredRepository());
  await fireEvent.changeText(screen.getByPlaceholderText(placeholder), 'Tom');
  expect(screen.getByRole('button', { name: 'Clear search' })).toHaveStyle({ marginRight: 6 });
});

test('the people field is a single ink underline that turns gold and 2px on focus', async () => {
  await renderWithPorts(<SearchPeopleScreen />, new DeferredRepository());
  const field = () => StyleSheet.flatten(screen.getByTestId('people-search-field').props.style);
  expect(field().borderWidth).toBeUndefined();
  expect(field()).toMatchObject({ borderBottomWidth: 1, borderBottomColor: light.text, borderRadius: 0 });
  expect(StyleSheet.flatten(screen.getByLabelText('Search people').props.style)).toMatchObject(type.input);
  await fireEvent(screen.getByLabelText('Search people'), 'focus');
  expect(field()).toMatchObject({ borderBottomWidth: 2, borderBottomColor: light.accent, paddingBottom: 7 });
  expect(StyleSheet.flatten(screen.getByRole('button', { name: 'Search' }).props.style)).toMatchObject({ backgroundColor: 'transparent', outlineStyle: 'solid', outlineWidth: 0 });
  await fireEvent.changeText(screen.getByLabelText('Search people'), 'A');
  expect(StyleSheet.flatten(screen.getByRole('button', { name: 'Clear search' }).props.style)).toMatchObject({ outlineStyle: 'solid', outlineWidth: 0 });
});

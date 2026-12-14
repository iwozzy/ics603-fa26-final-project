import { act, fireEvent, screen } from '@testing-library/react-native';
import * as ImagePicker from 'expo-image-picker';
import { StyleSheet, TextInput } from 'react-native';
import { light } from './theme';
import { fonts, type } from './typography';
import { DeferredMovieRepository, movieResult } from '../../../test-utils/fakes/movie-search';
import { renderMovieSearch } from '../../../test-utils/renderMovieSearch';
import SearchMoviesScreen from './SearchMoviesScreen';

test('movie copy, explicit submission, composition and loading action', async () => {
  const repository = new DeferredMovieRepository();
  await renderMovieSearch(<SearchMoviesScreen />, repository);
  expect(screen.getByText('Example searches:')).toBeTruthy();
  expect(screen.getByText('The Breakfast Club')).toBeTruthy();
  expect(screen.queryByText('Type a movie title')).toBeNull();
  expect(screen.getByText('Paste your movie list note')).toBeTruthy();
  expect(screen.getByText('Attach a photo or screenshot of your movie collection')).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Attach image' })).toBeTruthy();
  expect(screen.queryByLabelText('Attached image')).toBeNull();
  expect(screen.queryByText(/Add|Seen|Play|Details/)).toBeNull();
  const input = screen.getByLabelText('Search movies');
  expect(input.props.placeholder).toBe('Search for movies to add');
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

jest.mock('expo-image-picker', () => ({ launchImageLibraryAsync: jest.fn() }));
// Captures the screen's paste handler; the listener itself is tested in usePastedNote.test.
let mockOnNote: ((note: string) => void) | undefined;
jest.mock('./usePastedNote', () => ({ usePastedNote: (_input: unknown, onNote: (note: string) => void) => { mockOnNote = onNote; } }));
const launch = ImagePicker.launchImageLibraryAsync as jest.Mock;
const jpegFile = () => new File([new Uint8Array([0xff, 0xd8, 0xff, 0xe0])], 'a.jpg', { type: 'image/jpeg' });

async function renderWithChip(repository = new DeferredMovieRepository()) {
  await renderMovieSearch(<SearchMoviesScreen />, repository);
  launch.mockResolvedValueOnce({ canceled: false, assets: [{ file: jpegFile() }] });
  await fireEvent.press(screen.getByRole('button', { name: 'Attach image' }));
  return { repository, input: screen.getByLabelText('Search movies') };
}
const key = (input: ReturnType<typeof screen.getByLabelText>, name: string) => fireEvent(input, 'keyPress', { nativeEvent: { key: name } });
const caret = (input: ReturnType<typeof screen.getByLabelText>, start: number, end = start) => fireEvent(input, 'selectionChange', { nativeEvent: { selection: { start, end } } });

beforeEach(() => { launch.mockReset(); });

// The pressable that wraps an example's text.
const exampleTarget = (label: string) => {
  let node = screen.getByText(label).parent;
  while (node && node.props.tabIndex === undefined) node = node.parent;
  return node;
};

test('tapping The Breakfast Club fills the field and searches it', async () => {
  const repository = new DeferredMovieRepository();
  await renderMovieSearch(<SearchMoviesScreen />, repository);
  await fireEvent.press(screen.getByText('The Breakfast Club'));
  expect(repository.calls).toHaveLength(1);
  expect(repository.calls[0].query).toBe('The Breakfast Club');
  expect(screen.getByLabelText('Search movies').props.value).toBe('The Breakfast Club');
});

test('examples ignore taps while a search runs', async () => {
  const repository = new DeferredMovieRepository();
  await renderMovieSearch(<SearchMoviesScreen />, repository);
  const input = screen.getByLabelText('Search movies');
  await fireEvent.changeText(input, 'A');
  await fireEvent(input, 'submitEditing', { nativeEvent: {} });
  await fireEvent.press(screen.getByText('The Breakfast Club'));
  expect(repository.calls).toHaveLength(1);
  expect(screen.getByLabelText('Search movies').props.value).toBe('A');
});

test('an example replaces an attached chip', async () => {
  const { repository } = await renderWithChip();
  await fireEvent.press(screen.getByText('The Breakfast Club'));
  expect(repository.calls.map(call => call.query)).toEqual(['The Breakfast Club']);
  expect(repository.photoCalls).toHaveLength(0);
  expect(screen.queryByLabelText('Attached image')).toBeNull();
});

test('the movie example stays out of the tab order and the other examples stay plain text', async () => {
  await renderMovieSearch(<SearchMoviesScreen />, new DeferredMovieRepository());
  expect(exampleTarget('The Breakfast Club')?.props.tabIndex).toBe(-1);
  expect(exampleTarget('Paste your movie list note')).toBeNull();
  expect(exampleTarget('Attach a photo or screenshot of your movie collection')).toBeNull();
});

test('attach image picks one image and shows chip', async () => {
  const repository = new DeferredMovieRepository();
  await renderMovieSearch(<SearchMoviesScreen />, repository);
  const input = screen.getByLabelText('Search movies');
  await fireEvent.changeText(input, 'typed');
  launch.mockResolvedValueOnce({ canceled: false, assets: [{ file: jpegFile() }] });
  await fireEvent.press(screen.getByRole('button', { name: 'Attach image' }));
  expect(launch).toHaveBeenCalledWith({ mediaTypes: ['images'], allowsMultipleSelection: false });
  expect(screen.getByLabelText('Attached image')).toBeTruthy();
  expect(screen.getByLabelText('Search movies').props.value).toBe('');
  expect(repository.calls).toHaveLength(0);
  expect(repository.photoCalls).toHaveLength(0);
});

test('cancelled pick changes nothing', async () => {
  await renderMovieSearch(<SearchMoviesScreen />, new DeferredMovieRepository());
  await fireEvent.changeText(screen.getByLabelText('Search movies'), 'typed');
  launch.mockResolvedValueOnce({ canceled: true, assets: null });
  await fireEvent.press(screen.getByRole('button', { name: 'Attach image' }));
  expect(screen.queryByLabelText('Attached image')).toBeNull();
  expect(screen.getByLabelText('Search movies').props.value).toBe('typed');
});

test('backspace at start removes chip; backspace mid-text does not', async () => {
  const { input } = await renderWithChip();
  await fireEvent.changeText(input, 'abc');
  await caret(input, 3);
  await key(input, 'Backspace');
  expect(screen.getByLabelText('Attached image')).toBeTruthy();
  await caret(input, 0, 2);
  await key(input, 'Backspace');
  expect(screen.getByLabelText('Attached image')).toBeTruthy();
  await caret(input, 0);
  await key(input, 'Backspace');
  expect(screen.queryByLabelText('Attached image')).toBeNull();
  expect(screen.getByLabelText('Search movies').props.value).toBe('abc');
});

test('backspace in an empty composer removes chip', async () => {
  const { input } = await renderWithChip();
  await key(input, 'Backspace');
  expect(screen.queryByLabelText('Attached image')).toBeNull();
});

test('delete removes chip only when empty', async () => {
  const { input } = await renderWithChip();
  await fireEvent.changeText(input, 'a');
  await caret(input, 0);
  await key(input, 'Delete');
  expect(screen.getByLabelText('Attached image')).toBeTruthy();
  await fireEvent.changeText(input, '');
  expect(screen.getByLabelText('Attached image')).toBeTruthy();
  await key(input, 'Delete');
  expect(screen.queryByLabelText('Attached image')).toBeNull();
});

test('attach control hidden with results and returns after removing chip with empty composer', async () => {
  const { repository, input } = await renderWithChip();
  await fireEvent.press(screen.getByRole('button', { name: 'Search' }));
  expect(screen.getByRole('button', { name: 'Attach image' })).toBeTruthy();
  await act(() => repository.photoCalls[0].resolve({ movies: movieResult('Whiplash').movies }));
  expect(screen.getByText('Whiplash')).toBeTruthy();
  expect(screen.queryByRole('button', { name: 'Attach image' })).toBeNull();
  expect(screen.queryByText('Example searches:')).toBeNull();
  await key(input, 'Backspace');
  expect(screen.queryByLabelText('Attached image')).toBeNull();
  expect(screen.queryByText('Whiplash')).toBeNull();
  expect(screen.getByRole('button', { name: 'Attach image' })).toBeTruthy();
});

test('submit with chip calls searchPhoto and shows the duplicate spinner', async () => {
  const { repository, input } = await renderWithChip();
  await fireEvent.changeText(input, 'Whiplash');
  await fireEvent(input, 'submitEditing', { nativeEvent: {} });
  expect(repository.calls).toHaveLength(0);
  expect(repository.photoCalls).toHaveLength(1);
  expect(repository.photoCalls[0].image).toBeInstanceOf(File);
  expect(screen.getByRole('button', { name: 'Search' })).toBeDisabled();
  launch.mockResolvedValueOnce({ canceled: false, assets: [{ file: jpegFile() }] });
  await fireEvent.press(screen.getByRole('button', { name: 'Attach image' }));
  expect(screen.getByRole('button', { name: 'Search' })).not.toBeDisabled();
  expect(repository.photoCalls[0].signal.aborted).toBe(false);
});

test('backspace reads the live caret, not a stale tracked selection', async () => {
  // RN Web reports selection only on the DOM select event, so typing leaves the tracked copy at 0.
  const { input } = await renderWithChip();
  await fireEvent.changeText(input, 'abc');
  await fireEvent(input, 'keyPress', { nativeEvent: { key: 'Backspace' }, target: { selectionStart: 3, selectionEnd: 3 } });
  expect(screen.getByLabelText('Attached image')).toBeTruthy();
  await fireEvent(input, 'keyPress', { nativeEvent: { key: 'Backspace' }, target: { selectionStart: 0, selectionEnd: 0 } });
  expect(screen.queryByLabelText('Attached image')).toBeNull();
});

test('a picker failure is treated like a cancel', async () => {
  await renderMovieSearch(<SearchMoviesScreen />, new DeferredMovieRepository());
  await fireEvent.changeText(screen.getByLabelText('Search movies'), 'typed');
  const unhandled = jest.fn();
  process.on('unhandledRejection', unhandled);
  try {
    launch.mockRejectedValueOnce(new Error('Unsupported file type'));
    await fireEvent.press(screen.getByRole('button', { name: 'Attach image' }));
    await act(async () => { await new Promise(resolve => setTimeout(resolve, 0)); });
    expect(unhandled).not.toHaveBeenCalled();
  } finally { process.off('unhandledRejection', unhandled); }
  expect(screen.queryByLabelText('Attached image')).toBeNull();
  expect(screen.getByLabelText('Search movies').props.value).toBe('typed');
  launch.mockResolvedValueOnce({ canceled: false, assets: [{ file: jpegFile() }] });
  await fireEvent.press(screen.getByRole('button', { name: 'Attach image' }));
  expect(screen.getByLabelText('Attached image')).toBeTruthy();
});

test('clear removes text and chip', async () => {
  const { input } = await renderWithChip();
  await fireEvent.changeText(input, 'x');
  const focus = jest.spyOn(TextInput.prototype, 'focus');
  try {
    await fireEvent.press(screen.getByRole('button', { name: 'Clear search' }));
    expect(screen.queryByLabelText('Attached image')).toBeNull();
    expect(screen.getByLabelText('Search movies').props.value).toBe('');
    expect(screen.getByText('Example searches:')).toBeTruthy();
    expect(focus).toHaveBeenCalled();
    expect(screen.queryByRole('button', { name: 'Clear search' })).toBeNull();
  } finally { focus.mockRestore(); }
});

test('clear shows for a chip alone and for text alone', async () => {
  await renderWithChip();
  expect(screen.getByLabelText('Search movies').props.value).toBe('');
  expect(screen.getByRole('button', { name: 'Clear search' })).toBeTruthy();
  await fireEvent.press(screen.getByRole('button', { name: 'Clear search' }));
  expect(screen.queryByRole('button', { name: 'Clear search' })).toBeNull();
  await fireEvent.changeText(screen.getByLabelText('Search movies'), 'Heat');
  expect(screen.getByRole('button', { name: 'Clear search' })).toBeTruthy();
});

const longNote = 'x'.repeat(40);
async function renderWithNote(repository = new DeferredMovieRepository()) {
  await renderMovieSearch(<SearchMoviesScreen />, repository);
  await act(() => mockOnNote!(longNote));
  return { repository, input: screen.getByLabelText('Search movies') };
}

test('a pasted note shows its chip and searches the note', async () => {
  const { repository, input } = await renderWithNote();
  expect(screen.getByLabelText('Pasted note')).toBeTruthy();
  expect(flat(screen.getByLabelText('Pasted note'))).toMatchObject({ backgroundColor: light.surface, borderRadius: 999 });
  expect(flat(screen.getByText('Pasted note', { includeHiddenElements: true }))).toMatchObject({ ...type.hint, color: light.secondary });
  expect(input.props.value).toBe('');
  await fireEvent.press(screen.getByRole('button', { name: 'Search' }));
  expect(repository.calls.map(call => call.query)).toEqual([longNote]);
  expect(screen.getByRole('button', { name: 'Search' })).toBeDisabled();
});

test('backspace at the start removes the note chip', async () => {
  const { input } = await renderWithNote();
  await key(input, 'Backspace');
  expect(screen.queryByLabelText('Pasted note')).toBeNull();
});

test('clear removes the note chip', async () => {
  await renderWithNote();
  await fireEvent.press(screen.getByRole('button', { name: 'Clear search' }));
  expect(screen.queryByLabelText('Pasted note')).toBeNull();
  expect(screen.getByText('Example searches:')).toBeTruthy();
});

test('the clear button keeps 6 px from the search icon', async () => {
  await renderMovieSearch(<SearchMoviesScreen />, new DeferredMovieRepository());
  await fireEvent.changeText(screen.getByLabelText('Search movies'), 'Heat');
  expect(screen.getByRole('button', { name: 'Clear search' })).toHaveStyle({ marginRight: 6 });
});

const flat = (node: { props: { style?: unknown } }) => StyleSheet.flatten(node.props.style as never);

test('the movies field is a single ink underline that turns gold and 2px on focus, without shifting', async () => {
  await renderMovieSearch(<SearchMoviesScreen />, new DeferredMovieRepository());
  const field = () => flat(screen.getByTestId('movies-search-field'));
  expect(field().borderWidth).toBeUndefined();
  expect(field()).toMatchObject({ borderBottomWidth: 1, borderBottomColor: light.text, borderRadius: 0, paddingBottom: 8 });
  expect(flat(screen.getByLabelText('Search movies'))).toMatchObject({ ...type.input, color: light.text });
  await fireEvent(screen.getByLabelText('Search movies'), 'focus');
  expect(field()).toMatchObject({ borderBottomWidth: 2, borderBottomColor: light.accent, paddingBottom: 7 });
});

test('the movies search button is a bare icon, and examples are quiet Inter hints', async () => {
  await renderMovieSearch(<SearchMoviesScreen />, new DeferredMovieRepository());
  for (const name of ['Search', 'Attach image']) expect(flat(screen.getByRole('button', { name }))).toMatchObject({ outlineStyle: 'solid', outlineWidth: 0 });
  expect(flat(screen.getByRole('button', { name: 'Search' }))).toMatchObject({ backgroundColor: 'transparent' });
  expect(flat(screen.getByText('The Breakfast Club'))).toMatchObject({ ...type.hint, color: light.hint });
  expect(flat(screen.getByText('Example searches:'))).toMatchObject({ fontFamily: fonts.sans, color: light.hint });
});

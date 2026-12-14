import { act, fireEvent, render, screen, within } from '@testing-library/react-native';
import { AccessibilityInfo, Platform, StyleSheet } from 'react-native';
import { SuggestMovies } from '../../../application/use-cases/suggest-movies';
import { DeferredFollowing, movie, profile, profileStoreFor, snapshot, watchlist } from '../../../test-utils/fakes/following';
import { DeferredSuggestionRepository } from '../../../test-utils/fakes/movie-suggestions';
import { MovieSuggestionsContext } from './MovieSuggestionsContext';
import { ProfileContext } from './ProfileContext';
import { SuggestedPanel } from './SuggestedPanel';
import WatchlistScreen from './WatchlistScreen';

const mockFocus = { focused: true, listeners: new Set<(focused: boolean) => void>() };
jest.mock('expo-router', () => ({ useFocusEffect: (effect: () => (() => void) | void) => {
  const React = jest.requireActual<typeof import('react')>('react');
  React.useEffect(() => {
    let cleanup = mockFocus.focused ? effect() : undefined;
    const listener = (focused: boolean) => { if (focused) cleanup = effect(); else { cleanup?.(); cleanup = undefined; } };
    mockFocus.listeners.add(listener);
    return () => { mockFocus.listeners.delete(listener); cleanup?.(); };
  }, [effect]);
} }));
const setRouteFocused = (focused: boolean) => act(() => { mockFocus.focused = focused; for (const listener of [...mockFocus.listeners]) listener(focused); });

const WAND = 'Ask Lumière for suggestions';
const flush = async () => { for (let i = 0; i < 20; i++) await Promise.resolve(); };
const pointer = (pointerType = 'mouse') => ({ pointerType, clientX: 0, clientY: 0, pointerId: 1 });
const suggestionRows = () => screen.queryAllByTestId(/^movie-suggestion-/);
const fade = () => act(() => { jest.advanceTimersByTime(300); });

async function setup(element: 'panel' | 'screen' = 'panel') {
  const repository = new DeferredSuggestionRepository();
  const fake = new DeferredFollowing();
  const store = profileStoreFor(fake);
  store.start(); fake.profileCalls[0].resolve(profile(snapshot(), watchlist())); await flush();
  const view = await render(<ProfileContext.Provider value={store}>
    <MovieSuggestionsContext.Provider value={{ suggestMovies: new SuggestMovies(repository) }}>
      {element === 'panel' ? <SuggestedPanel active /> : <WatchlistScreen />}
    </MovieSuggestionsContext.Provider>
  </ProfileContext.Provider>);
  if (element === 'screen') await act(() => { fake.profileCalls.at(-1)!.resolve(profile(snapshot(), watchlist())); });
  return { repository, fake, store, ...view };
}

beforeEach(() => { jest.useFakeTimers(); jest.replaceProperty(Platform, 'OS', 'web'); mockFocus.focused = true; });
afterEach(() => { jest.useRealTimers(); jest.restoreAllMocks(); });

test('shows the wand when idle', async () => {
  const h = await setup();
  expect(screen.getByRole('button', { name: WAND })).toBeTruthy();
  expect(screen.queryByText('Lumière is finding suggestions')).toBeNull();
  expect(h.repository.calls).toHaveLength(0);
  await h.unmount(); h.store.stop();
});

test('casting is announced and busy', async () => {
  const h = await setup();
  expect(screen.getByTestId('suggested-panel')).toHaveProp('aria-busy', false);
  await fireEvent.press(screen.getByRole('button', { name: WAND }));
  expect(h.repository.calls).toHaveLength(1);
  const region = screen.getByTestId('suggestion-status');
  expect(region).toHaveProp('aria-live', 'polite');
  expect(within(region).getByText('Lumière is finding suggestions')).toBeTruthy();
  expect(screen.getByTestId('suggested-panel')).toHaveProp('aria-busy', true);
  expect(screen.getByRole('button', { name: WAND })).toBeDisabled();
  await h.unmount(); h.store.stop();
});

test('results replace the wand after the fade', async () => {
  const h = await setup();
  await fireEvent.press(screen.getByRole('button', { name: WAND }));
  await act(() => { h.repository.calls[0].resolve([movie(1), movie(2), movie(3)]); });
  await fade();
  expect(screen.queryByRole('button', { name: WAND })).toBeNull();
  expect(screen.queryByText('Lumière is finding suggestions')).toBeNull();
  expect(screen.getByTestId('suggested-panel')).toHaveProp('aria-busy', false);
  expect(suggestionRows().map(node => node.props.testID)).toEqual(['movie-suggestion-0', 'movie-suggestion-1', 'movie-suggestion-2']);
  expect(within(screen.getByTestId('movie-suggestion-0')).getByText('Movie 1')).toBeTruthy();
  await h.unmount(); h.store.stop();
});

test('rows act like search results', async () => {
  const h = await setup();
  await fireEvent.press(screen.getByRole('button', { name: WAND }));
  await act(() => { h.repository.calls[0].resolve([movie(1), movie(2)]); });
  await fade();
  const row = within(screen.getByTestId('movie-suggestion-0'));
  await fireEvent(row.getByText('Movie 1'), 'pointerEnter', pointer());
  await fireEvent.press(row.getByRole('button', { name: 'Add +' }));
  expect(row.getByText('Added ✓')).toBeTruthy();
  expect(row.getByRole('status').props.accessibilityLabel).toBe('Added ✓');
  expect(StyleSheet.flatten(within(row.getByRole('status')).getByTestId('pill').props.style).borderWidth).toBeUndefined();
  expect(row.getByRole('button', { name: 'Seen?' })).toBeTruthy();
  await act(flush);
  expect(h.fake.saveCalls.map(c => [c.identity.providerId, c.seen])).toEqual([[1, false]]);
  expect(suggestionRows()).toHaveLength(2);
  expect(screen.queryByRole('button', { name: 'Remove' })).toBeNull();
  await h.unmount(); h.store.stop();
});

test.each(['empty', 'failure'])('blank (%s) leaves no wand and no rows', async kind => {
  const h = await setup();
  await fireEvent.press(screen.getByRole('button', { name: WAND }));
  await act(() => { if (kind === 'empty') h.repository.calls[0].resolve([]); else h.repository.calls[0].reject(new Error('offline')); });
  await fade();
  expect(screen.queryByRole('button', { name: WAND })).toBeNull();
  expect(suggestionRows()).toHaveLength(0);
  expect(screen.queryByText(/./)).toBeNull();
  expect(screen.getByTestId('suggested-panel')).toHaveProp('aria-busy', false);
  await h.unmount(); h.store.stop();
});

test('keeps casting across blur', async () => {
  const h = await setup('screen');
  await fireEvent.press(screen.getByRole('tab', { name: 'Suggested' }));
  await fireEvent.press(screen.getByRole('button', { name: WAND }));
  await fireEvent.press(screen.getByRole('tab', { name: 'Saved' }));
  await setRouteFocused(false);
  await act(() => { h.repository.calls[0].resolve([movie(1), movie(2), movie(3)]); });
  await fade();
  await setRouteFocused(true);
  await act(() => { h.fake.profileCalls.at(-1)!.resolve(profile(snapshot(), watchlist())); });
  expect(h.repository.calls[0].signal.aborted).toBe(false);
  await fireEvent.press(screen.getByRole('tab', { name: 'Suggested' }));
  expect(suggestionRows()).toHaveLength(3);
  expect(screen.queryByRole('button', { name: WAND })).toBeNull();
  expect(h.repository.calls).toHaveLength(1);
  await h.unmount(); h.store.stop();
});

test('sparks fall while casting', async () => {
  const h = await setup();
  await act(flush);
  await fireEvent.press(screen.getByRole('button', { name: WAND }));
  await act(() => { jest.advanceTimersByTime(1000); });
  expect(screen.queryAllByTestId('spell-spark', { includeHiddenElements: true }).length).toBeGreaterThan(0);
  await h.unmount(); h.store.stop();
});

test('reduced motion skips particles', async () => {
  jest.spyOn(AccessibilityInfo, 'isReduceMotionEnabled').mockResolvedValue(true);
  const h = await setup();
  await act(flush);
  await fireEvent.press(screen.getByRole('button', { name: WAND }));
  await act(() => { jest.advanceTimersByTime(1000); });
  expect(screen.queryAllByTestId('spell-spark', { includeHiddenElements: true })).toHaveLength(0);
  expect(screen.getByText('Lumière is finding suggestions')).toBeTruthy();
  await h.unmount(); h.store.stop();
});

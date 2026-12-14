import type { ReactNode } from 'react';
import { act, fireEvent, render, screen, within } from '@testing-library/react-native';
import { Platform, StyleSheet } from 'react-native';
import WatchlistScreen from './WatchlistScreen';
import { ProfileContext } from './ProfileContext';
import { MovieSuggestionsContext } from './MovieSuggestionsContext';
import { SuggestMovies } from '../../../application/use-cases/suggest-movies';
import { DeferredSuggestionRepository } from '../../../test-utils/fakes/movie-suggestions';
import type { WatchlistSnapshot } from '../../../domain/watchlist';
import { DeferredFollowing, movie, profile, profileStoreFor, snapshot, watchlist } from '../../../test-utils/fakes/following';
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

const suggestions = { suggestMovies: new SuggestMovies(new DeferredSuggestionRepository()) };
const Suggestions = ({ children }: { children: ReactNode }) => <MovieSuggestionsContext.Provider value={suggestions}>{children}</MovieSuggestionsContext.Provider>;
const flush = async () => { for (let i = 0; i < 20; i++) await Promise.resolve(); };
const pointer = (pointerType = 'touch', clientX = 0) => ({ pointerType, clientX, clientY: 0, pointerId: 1 });
/** The one visible tab panel; hidden panels are excluded from queries. */
const panel = () => within(screen.getByTestId(/^watchlist-panel-/));
const titles = () => panel().queryAllByText(/^Movie /).map(node => node.props.children);
const row = (id: number) => within(screen.getByTestId('watchlist-movie-tmdb:' + id));
const selectTab = (name: 'Saved' | 'Seen' | 'Suggested') => fireEvent.press(screen.getByRole('tab', { name }));
/** Hover the row with a mouse, then press one of its now visible actions. */
async function press(id: number, name: string) {
  await fireEvent(screen.getByText('Movie ' + id), 'pointerEnter', pointer('mouse'));
  await fireEvent.press(row(id).getByRole('button', { name }));
}
async function loaded(saved: WatchlistSnapshot) {
  const fake = new DeferredFollowing();
  const store = profileStoreFor(fake);
  store.start(); fake.profileCalls[0].resolve(profile(snapshot(), saved)); await flush();
  const view = await render(<ProfileContext.Provider value={store}><Suggestions><WatchlistScreen /></Suggestions></ProfileContext.Provider>);
  await act(() => { fake.profileCalls.at(-1)!.resolve(profile(snapshot(), saved)); });
  return { fake, store, ...view };
}
beforeEach(() => { jest.replaceProperty(Platform, 'OS', 'web'); mockFocus.focused = true; });
afterEach(() => { jest.restoreAllMocks(); });

const savedHint = "A list of movies you've saved", seenHint = "A list of movies you've marked as seen";

test('empty Saved and Seen tabs show their faint hints', async () => {
  const h = await loaded(watchlist());
  expect(panel().getByText(savedHint)).toBeTruthy();
  await selectTab('Seen');
  expect(panel().getByText(seenHint)).toBeTruthy();
  await selectTab('Suggested');
  expect(panel().queryByText(savedHint)).toBeNull(); expect(panel().queryByText(seenHint)).toBeNull();
  await h.unmount(); h.store.stop();
});

test('one saved, unseen movie: Saved has no hint and Seen does', async () => {
  const h = await loaded(watchlist(1));
  expect(panel().queryByText(savedHint)).toBeNull();
  await selectTab('Seen');
  expect(panel().getByText(seenHint)).toBeTruthy();
  await h.unmount(); h.store.stop();
});

test.each(['loading', 'failed'])('Watchlist content remains blank during %s', async kind => {
  const fake = new DeferredFollowing();
  const store = profileStoreFor(fake);
  store.start();
  const view = await render(<ProfileContext.Provider value={store}><Suggestions><WatchlistScreen /></Suggestions></ProfileContext.Provider>);
  if (kind !== 'loading') await act(() => { fake.profileCalls.at(-1)!.reject(new Error('offline')); });
  expect(panel().queryByText(/./)).toBeNull();
  expect(screen.queryByRole('button')).toBeNull();
  await view.unmount(); store.stop();
});

test('entering refreshes the profile', async () => {
  const fake = new DeferredFollowing();
  const store = profileStoreFor(fake);
  store.start(); fake.profileCalls[0].resolve(profile()); await flush();
  expect(fake.profileCalls).toHaveLength(1);
  const view = await render(<ProfileContext.Provider value={store}><Suggestions><WatchlistScreen /></Suggestions></ProfileContext.Provider>);
  expect(fake.profileCalls).toHaveLength(2);
  await view.unmount(); store.stop();
});

test('rows render in store order with year and one-line overview', async () => {
  const saved: WatchlistSnapshot = { limit: 10, movies: [
    { ...movie(3, null), overview: 'Undated\n overview', seen: false },
    { ...movie(1, '2020-05-01'), overview: 'Newest', seen: false },
    { ...movie(2, '2013-01-01'), overview: null, seen: false },
  ] };
  const h = await loaded(saved);
  expect(titles()).toEqual(['Movie 3', 'Movie 1', 'Movie 2']);
  expect(row(3).getByTestId('movie-search-metadata').props.children).toBe('Undated overview');
  expect(row(3).getByTestId('movie-search-metadata').props.numberOfLines).toBe(1);
  expect(row(1).getByTestId('movie-search-metadata').props.children).toBe('2020 · Newest');
  expect(row(2).getByTestId('movie-search-metadata').props.children).toBe('2013');
  await h.unmount(); h.store.stop();
});

test('revealed row offers Remove and Seen? for unseen, Remove and Seen ✓ for seen, both as buttons', async () => {
  const h = await loaded(watchlist(1, -2));
  expect(row(1).getAllByRole('button').map(b => b.props.accessibilityLabel)).toEqual(['Remove', 'Seen?']);
  expect(screen.queryByRole('status')).toBeNull();
  const remove = row(1).getByRole('button', { name: 'Remove' });
  expect(remove).toHaveStyle({ opacity: 0 });
  await fireEvent(screen.getByText('Movie 1'), 'pointerEnter', pointer('mouse'));
  expect(remove).toHaveStyle({ opacity: 1 });
  expect(row(1).getByRole('button', { name: 'Seen?' })).toHaveStyle({ opacity: 1 });
  await selectTab('Seen');
  expect(row(2).getAllByRole('button').map(b => b.props.accessibilityLabel)).toEqual(['Remove', 'Seen ✓']);
  await h.unmount(); h.store.stop();
});

test('Remove removes the row immediately and sends one remove', async () => {
  const h = await loaded(watchlist(1, 2));
  await press(1, 'Remove');
  expect(titles()).toEqual(['Movie 2']);
  await act(flush);
  expect(h.fake.removeCalls.map(c => c.identity.providerId)).toEqual([1]);
  await act(() => { h.fake.removeCalls[0].resolve(); }); await act(flush);
  expect(titles()).toEqual(['Movie 2']);
  expect(h.fake.removeCalls).toHaveLength(1);
  await h.unmount(); h.store.stop();
});

test('failed Remove restores the row in its position', async () => {
  const h = await loaded(watchlist(1, 2, 3));
  await press(2, 'Remove');
  expect(titles()).toEqual(['Movie 1', 'Movie 3']);
  await act(flush); await act(() => { h.fake.removeCalls[0].reject(new Error('failed')); }); await act(flush);
  expect(titles()).toEqual(['Movie 1', 'Movie 2', 'Movie 3']);
  await h.unmount(); h.store.stop();
});

test('lands on Saved', async () => {
  const h = await loaded(watchlist(1, -2, 3));
  expect(screen.getByRole('tab', { name: 'Saved' })).toBeSelected();
  expect(screen.getByRole('tab', { name: 'Seen' })).not.toBeSelected();
  expect(screen.getByRole('tab', { name: 'Suggested' })).not.toBeSelected();
  expect(titles()).toEqual(['Movie 1', 'Movie 3']);
  await h.unmount(); h.store.stop();
});

test('Seen tab lists seen movies with Remove and Seen ✓', async () => {
  const h = await loaded(watchlist(1, -2, -3));
  await selectTab('Seen');
  expect(screen.getByRole('tab', { name: 'Seen' })).toBeSelected();
  expect(titles()).toEqual(['Movie 2', 'Movie 3']);
  expect(row(2).getAllByRole('button').map(b => b.props.accessibilityLabel)).toEqual(['Remove', 'Seen ✓']);
  // Seen ✓ stays an outlined, pressable undo; Remove is the outlined second choice.
  for (const name of ['Remove', 'Seen ✓']) {
    expect(StyleSheet.flatten(within(row(2).getByRole('button', { name })).getByTestId('pill').props.style)).toMatchObject({ borderWidth: 1, backgroundColor: 'transparent' });
  }
  expect(row(2).getByText('Seen ✓')).toBeTruthy();
  await h.unmount(); h.store.stop();
});

test('Seen? on Saved moves the row to Seen', async () => {
  const h = await loaded(watchlist(1, 2));
  await press(1, 'Seen?');
  expect(titles()).toEqual(['Movie 2']);
  await act(flush);
  expect(h.fake.setSeenCalls.map(c => [c.identity.providerId, c.seen])).toEqual([[1, true]]);
  await act(() => { h.fake.setSeenCalls[0].resolve(); }); await act(flush);
  expect(titles()).toEqual(['Movie 2']);
  await selectTab('Seen');
  expect(titles()).toEqual(['Movie 1']);
  expect(row(1).getAllByRole('button').map(b => b.props.accessibilityLabel)).toEqual(['Remove', 'Seen ✓']);
  await h.unmount(); h.store.stop();
});

test('failed Seen? restores the row on Saved', async () => {
  const h = await loaded(watchlist(1, 2, 3));
  await press(2, 'Seen?');
  expect(titles()).toEqual(['Movie 1', 'Movie 3']);
  await act(flush); await act(() => { h.fake.setSeenCalls[0].reject(new Error('failed')); }); await act(flush);
  expect(titles()).toEqual(['Movie 1', 'Movie 2', 'Movie 3']);
  await selectTab('Seen');
  expect(titles()).toEqual([]);
  await h.unmount(); h.store.stop();
});

test('Seen ✓ on Seen moves the row back to Saved', async () => {
  const h = await loaded(watchlist(-1, 2));
  await selectTab('Seen');
  await press(1, 'Seen ✓');
  expect(titles()).toEqual([]);
  await act(flush);
  expect(h.fake.setSeenCalls.map(c => [c.identity.providerId, c.seen])).toEqual([[1, false]]);
  await act(() => { h.fake.setSeenCalls[0].resolve(); }); await act(flush);
  await selectTab('Saved');
  expect(titles()).toEqual(['Movie 1', 'Movie 2']);
  expect(row(1).getAllByRole('button').map(b => b.props.accessibilityLabel)).toEqual(['Remove', 'Seen?']);
  await h.unmount(); h.store.stop();
});

test('selected tab survives blur and refocus', async () => {
  const h = await loaded(watchlist(1, -2));
  await selectTab('Seen');
  const calls = h.fake.profileCalls.length;
  await setRouteFocused(false);
  expect(screen.queryByTestId(/^watchlist-panel-/)).toBeNull();
  await setRouteFocused(true);
  expect(h.fake.profileCalls.length).toBe(calls + 1);
  await act(() => { h.fake.profileCalls.at(-1)!.resolve(profile(snapshot(), watchlist(1, -2))); });
  expect(screen.getByRole('tab', { name: 'Seen' })).toBeSelected();
  expect(titles()).toEqual(['Movie 2']);
  await h.unmount(); h.store.stop();
});

test('Suggested panel is reachable', async () => {
  const h = await loaded(watchlist(1));
  await selectTab('Suggested');
  expect(screen.getByRole('tab', { name: 'Suggested' })).toBeSelected();
  expect(screen.getByTestId('watchlist-panel-suggested')).toBeTruthy();
  expect(titles()).toEqual([]);
  expect(screen.getByRole('button', { name: 'Ask Lumière for suggestions' })).toBeTruthy();
  await h.unmount(); h.store.stop();
});

test('removing the last movie shows the hint', async () => {
  const h = await loaded(watchlist(1));
  await press(1, 'Remove');
  expect(titles()).toEqual([]); expect(panel().getByText(savedHint)).toBeTruthy();
  expect(screen.queryByRole('button')).toBeNull();
  await act(flush); await act(() => { h.fake.removeCalls[0].resolve(); }); await act(flush);
  expect(titles()).toEqual([]); expect(panel().getByText(savedHint)).toBeTruthy();
  await h.unmount(); h.store.stop();
});

test('the action backdrop of a row shows only while its actions are revealed', async () => {
  const h = await loaded(watchlist(1));
  expect(row(1).getByTestId('action-backdrop')).toHaveStyle({ opacity: 0, pointerEvents: 'none' });
  await fireEvent(screen.getByText('Movie 1'), 'pointerEnter', pointer('mouse'));
  expect(row(1).getByTestId('action-backdrop')).toHaveStyle({ opacity: 1 });
  await h.unmount(); h.store.stop();
});

test('first touch only reveals; second touch on Remove activates once', async () => {
  const h = await loaded(watchlist(1, 2));
  const button = row(1).getByRole('button', { name: 'Remove' });
  await fireEvent(button, 'pointerDown', pointer()); await fireEvent(button, 'pointerUp', pointer()); await fireEvent.press(button);
  await act(flush); expect(h.fake.removeCalls).toHaveLength(0); expect(button).toHaveStyle({ opacity: 1 });
  await fireEvent(button, 'pointerDown', pointer()); await fireEvent(button, 'pointerUp', pointer()); await fireEvent.press(button);
  await act(flush); expect(h.fake.removeCalls).toHaveLength(1);
  expect(titles()).toEqual(['Movie 2']);
  await h.unmount(); h.store.stop();
});

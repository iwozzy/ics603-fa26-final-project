import { act, fireEvent, render, screen, within } from '@testing-library/react-native';
import { Platform, StyleSheet } from 'react-native';
import type { MovieSearchCandidate } from '../../../domain/movie-search';
import type { WatchlistSnapshot } from '../../../domain/watchlist';
import { DeferredFollowing, movie, profile, profileStoreFor, snapshot, watchlist } from '../../../test-utils/fakes/following';
import { movieResult } from '../../../test-utils/fakes/movie-search';
import { MovieSearchResults } from './MovieSearchResults';
import { ProfileContext } from './ProfileContext';

beforeEach(() => { jest.replaceProperty(Platform, 'OS', 'web'); });
afterEach(() => { jest.restoreAllMocks(); });
const flush = async () => { for (let i = 0; i < 20; i++) await Promise.resolve(); };
const pointer = (pointerType = 'touch') => ({ pointerType, clientX: 0, clientY: 0, pointerId: 1 });
async function setup(movies: readonly MovieSearchCandidate[] = [movie(1), movie(2)], saved: WatchlistSnapshot | null = watchlist()) {
  const fake = new DeferredFollowing();
  const store = profileStoreFor(fake);
  store.start();
  if (saved) { fake.profileCalls[0].resolve(profile(snapshot(), saved)); await flush(); }
  const view = await render(<ProfileContext.Provider value={store}><MovieSearchResults movies={movies} resultSetKey="query" /></ProfileContext.Provider>);
  return { fake, store, ...view };
}
const row = (position: number) => within(screen.getByTestId('movie-search-result-' + position));
const tap = async (node: Parameters<typeof fireEvent>[0]) => { await fireEvent(node, 'pointerDown', pointer()); await fireEvent(node, 'pointerUp', pointer()); };
const hover = (position: number) => fireEvent(row(position).getByText(/^Movie /), 'pointerEnter', pointer('mouse'));
const labels = (position: number) => [
  ...row(position).queryAllByRole('button').map(node => node.props.accessibilityLabel as string),
  ...row(position).queryAllByRole('status').map(node => node.props.accessibilityLabel as string),
].sort();

test('test_duplicate_movie_ids_have_separate_rows', async () => {
  const movies = Array.from({ length: 7 }, (_, i) => movieResult('Title ' + i).movies[0]);
  const { unmount, store } = await setup(movies);
  for (let i = 0; i < 7; i++) expect(row(i).getByText('Title ' + i)).toBeTruthy();
  await unmount(); store.stop();
});

test('reveals Add + and Seen? on hover', async () => {
  const { unmount, store } = await setup();
  const add = row(0).getByRole('button', { name: 'Add +' }), seen = row(0).getByRole('button', { name: 'Seen?' });
  expect(add).toHaveStyle({ opacity: 0 }); expect(seen).toHaveStyle({ opacity: 0 });
  await hover(0);
  expect(add).toHaveStyle({ opacity: 1 }); expect(seen).toHaveStyle({ opacity: 1 });
  expect(row(1).getByRole('button', { name: 'Add +' })).toHaveStyle({ opacity: 0 });
  await unmount(); store.stop();
});

test('Add + shows Added and Seen?', async () => {
  const { fake, unmount, store } = await setup();
  await hover(0);
  await fireEvent.press(row(0).getByRole('button', { name: 'Add +' }));
  expect(labels(0)).toEqual(['Added ✓', 'Seen?']);
  await act(flush);
  expect(fake.saveCalls.map(c => [c.identity.providerId, c.seen])).toEqual([[1, false]]);
  await act(async () => { fake.saveCalls[0].resolve(watchlist(1)); await flush(); });
  expect(labels(0)).toEqual(['Added ✓', 'Seen?']);
  await unmount(); store.stop();
});

test('Seen? on unsaved shows Added and Seen ✓', async () => {
  const { fake, unmount, store } = await setup();
  await hover(0);
  await fireEvent.press(row(0).getByRole('button', { name: 'Seen?' }));
  expect(labels(0)).toEqual(['Added ✓', 'Seen ✓']);
  await act(flush);
  expect(fake.saveCalls.map(c => [c.identity.providerId, c.seen])).toEqual([[1, true]]);
  await unmount(); store.stop();
});

test('Seen? on added shows Seen ✓', async () => {
  const { fake, unmount, store } = await setup([movie(1)], watchlist(1));
  await hover(0);
  expect(labels(0)).toEqual(['Added ✓', 'Seen?']);
  await fireEvent.press(row(0).getByRole('button', { name: 'Seen?' }));
  expect(labels(0)).toEqual(['Added ✓', 'Seen ✓']);
  await act(flush);
  expect(fake.saveCalls.map(c => c.seen)).toEqual([true]);
  await unmount(); store.stop();
});

test('failed save restores labels', async () => {
  const { fake, unmount, store } = await setup();
  await hover(0);
  await fireEvent.press(row(0).getByRole('button', { name: 'Seen?' }));
  await act(flush);
  await act(async () => { fake.saveCalls[0].reject(new Error('missing movie')); await flush(); });
  expect(labels(0)).toEqual(['Add +', 'Seen?']);
  expect(fake.profileCalls).toHaveLength(1);
  await unmount(); store.stop();
});

test('no actions before profile is ready', async () => {
  const { fake, unmount, store } = await setup([movie(1)], null);
  expect(labels(0)).toEqual([]);
  await act(async () => { fake.profileCalls[0].reject(new Error('offline')); await flush(); });
  expect(labels(0)).toEqual([]);
  await unmount(); store.stop();
});

test('at cap unsaved movies show no actions', async () => {
  const { unmount, store } = await setup([movie(11), movie(1)], watchlist(1, 2, 3, 4, 5, 6, 7, 8, 9, 10));
  expect(labels(0)).toEqual([]);
  expect(labels(1)).toEqual(['Added ✓', 'Seen?']);
  await unmount(); store.stop();
});

test('at cap a saved unseen movie still offers Seen?', async () => {
  const { fake, unmount, store } = await setup([movie(3), movie(4)], watchlist(1, 2, 3, -4, 5, 6, 7, 8, 9, 10));
  expect(labels(1)).toEqual(['Added ✓', 'Seen ✓']);
  await hover(0);
  await fireEvent.press(row(0).getByRole('button', { name: 'Seen?' }));
  expect(labels(0)).toEqual(['Added ✓', 'Seen ✓']);
  await act(flush);
  expect(fake.saveCalls.map(c => [c.identity.providerId, c.seen])).toEqual([[3, true]]);
  await unmount(); store.stop();
});

test('a pending add at the cap hides actions on other unsaved movies', async () => {
  const { unmount, store } = await setup([movie(10), movie(11)], watchlist(1, 2, 3, 4, 5, 6, 7, 8, 9));
  await hover(0);
  await fireEvent.press(row(0).getByRole('button', { name: 'Add +' }));
  expect(labels(1)).toEqual([]);
  await unmount(); store.stop();
});

test('duplicate movies share state but not selection', async () => {
  const { unmount, store } = await setup([movie(1), movie(2), movie(1)]);
  const first = row(0).getByText('Movie 1');
  await fireEvent(first, 'pointerDown', pointer()); await fireEvent(first, 'pointerUp', pointer());
  expect(row(0).getByRole('button', { name: 'Add +' })).toHaveStyle({ opacity: 1 });
  expect(row(2).getByRole('button', { name: 'Add +' })).toHaveStyle({ opacity: 0 });
  const add = row(0).getByRole('button', { name: 'Add +' });
  await fireEvent(add, 'pointerDown', pointer()); await fireEvent(add, 'pointerUp', pointer());
  await fireEvent.press(add);
  expect(labels(0)).toEqual(['Added ✓', 'Seen?']);
  expect(labels(2)).toEqual(['Added ✓', 'Seen?']);
  expect(row(2).getByRole('status')).toHaveStyle({ opacity: 0 });
  await hover(2);
  expect(row(2).getByRole('status')).toHaveStyle({ opacity: 1 });
  await unmount(); store.stop();
});

test('statuses are not buttons', async () => {
  const { unmount, store } = await setup([movie(1)], watchlist(-1));
  expect(row(0).queryAllByRole('button')).toHaveLength(0);
  expect(row(0).getAllByRole('status')).toHaveLength(2);
  expect(row(0).getByText('Added ✓')).toBeTruthy();
  expect(row(0).getByText('Seen ✓')).toBeTruthy();
  for (const status of row(0).getAllByRole('status')) expect(StyleSheet.flatten(within(status).getByTestId('pill').props.style).borderWidth).toBeUndefined();
  await unmount(); store.stop();
});

test('touch selection clears when results are replaced and when inactive', async () => {
  const { rerender, unmount, store } = await setup([movie(1)]);
  const name = row(0).getByText('Movie 1');
  await fireEvent(name, 'pointerDown', pointer()); await fireEvent(name, 'pointerUp', pointer());
  expect(row(0).getByRole('button', { name: 'Add +' })).toHaveStyle({ opacity: 1 });
  await rerender(<ProfileContext.Provider value={store}><MovieSearchResults movies={[movie(1)]} resultSetKey="query" active={false} /></ProfileContext.Provider>);
  expect(row(0).getByRole('button', { name: 'Add +' })).toHaveStyle({ opacity: 0 });
  await rerender(<ProfileContext.Provider value={store}><MovieSearchResults movies={[movie(1)]} resultSetKey="query" /></ProfileContext.Provider>);
  expect(row(0).getByRole('button', { name: 'Add +' })).toHaveStyle({ opacity: 0 });
  await unmount(); store.stop();
});

jest.mock('expo-router', () => ({ useFocusEffect: (effect: () => void) => { const React = jest.requireActual<typeof import('react')>('react'); React.useEffect(effect, [effect]); } }));

test('a second tap on the selected movie hides its actions and a third shows them', async () => {
  const { unmount, store } = await setup([movie(1)]);
  const add = () => row(0).getByRole('button', { name: 'Add +' });
  await tap(row(0).getByText('Movie 1')); expect(add()).toHaveStyle({ opacity: 1 });
  await tap(row(0).getByText('Movie 1')); expect(add()).toHaveStyle({ opacity: 0, pointerEvents: 'none' });
  await tap(row(0).getByText('Movie 1')); expect(add()).toHaveStyle({ opacity: 1 });
  await unmount(); store.stop();
});

test('a tap on a revealed action or status keeps the actions shown', async () => {
  const { unmount, store } = await setup([movie(1)]);
  await tap(row(0).getByText('Movie 1'));
  const add = row(0).getByRole('button', { name: 'Add +' });
  await tap(add); await fireEvent.press(add);
  expect(labels(0)).toEqual(['Added ✓', 'Seen?']);
  expect(row(0).getByRole('button', { name: 'Seen?' })).toHaveStyle({ opacity: 1 });
  await tap(row(0).getByRole('status'));
  expect(row(0).getByRole('status')).toHaveStyle({ opacity: 1 });
  await tap(row(0).getByText('Movie 1'));
  expect(row(0).getByRole('button', { name: 'Seen?' })).toHaveStyle({ opacity: 0 });
  await unmount(); store.stop();
});

test('a drag across the selected row keeps its actions shown', async () => {
  const { unmount, store } = await setup([movie(1)]);
  const name = row(0).getByText('Movie 1');
  await tap(name);
  await fireEvent(name, 'pointerDown', pointer()); await fireEvent(name, 'pointerMove', { ...pointer(), clientX: 30 }); await fireEvent(name, 'pointerUp', { ...pointer(), clientX: 30 });
  expect(row(0).getByRole('button', { name: 'Add +' })).toHaveStyle({ opacity: 1 });
  await unmount(); store.stop();
});

test('native: pressing the selected row again hides its actions; pressing an action does not', async () => {
  jest.replaceProperty(Platform, 'OS', 'ios');
  const { unmount, store } = await setup([movie(1)]);
  await fireEvent.press(row(0).getByText('Movie 1'));
  await fireEvent.press(row(0).getByRole('button', { name: 'Add +' }));
  expect(labels(0)).toEqual(['Added ✓', 'Seen?']);
  expect(row(0).getByRole('button', { name: 'Seen?' })).toHaveStyle({ opacity: 1 });
  await fireEvent.press(row(0).getByText('Movie 1'));
  expect(row(0).getByRole('button', { name: 'Seen?' })).toHaveStyle({ opacity: 0 });
  await unmount(); store.stop();
});

import { act, fireEvent, render, screen, within } from '@testing-library/react-native';
import { Platform } from 'react-native';
import FollowingScreen from './FollowingScreen';
import { ProfileContext } from './ProfileContext';
import { DeferredFollowing, profileStoreFor, snapshot } from '../../../test-utils/fakes/following';
jest.mock('expo-router', () => ({ useFocusEffect: (effect: () => void) => { const React = jest.requireActual<typeof import('react')>('react'); React.useEffect(effect, [effect]); } }));

test('an empty following list shows a faint hint', async () => {
  const fake = new DeferredFollowing();
  const store = profileStoreFor(fake);
  store.start();
  const view = await render(<ProfileContext.Provider value={store}><FollowingScreen /></ProfileContext.Provider>);
  await act(() => { fake.profileCalls[0].resolve(snapshot()); });
  expect(screen.getByText('A list of cast & crew you follow')).toBeTruthy();
  expect(screen.queryByRole('button')).toBeNull();
  await view.unmount(); store.stop();
});

test.each(['loading', 'failed'])('Following content remains blank during %s', async kind => {
  const fake = new DeferredFollowing();
  const store = profileStoreFor(fake);
  store.start();
  const view = await render(<ProfileContext.Provider value={store}><FollowingScreen /></ProfileContext.Provider>);
  expect(fake.profileCalls).toHaveLength(1);
  if (kind !== 'loading') await act(() => { fake.profileCalls[0].reject(new Error('offline')); });
  expect(screen.queryByRole('progressbar')).toBeNull();
  expect(screen.queryByText(/./)).toBeNull();
  expect(screen.queryByRole('button')).toBeNull();
  await view.unmount(); store.stop();
});

test('Following preserves server ordering and confirmed rows on refresh failure', async () => {
  const fake = new DeferredFollowing();
  const store = profileStoreFor(fake);
  store.start(); fake.profileCalls[0].resolve(snapshot(3, 2, 1)); await Promise.resolve();
  const view = await render(<ProfileContext.Provider value={store}><FollowingScreen /></ProfileContext.Provider>);
  expect(screen.getAllByText(/Person/).map(node => node.props.children)).toEqual(['Person 3', 'Person 2', 'Person 1']);
  expect(screen.getByLabelText('Person 3 silhouette')).toBeTruthy();
  await act(() => fake.profileCalls.at(-1)!.reject(new Error('refresh failed')));
  expect(screen.getAllByText(/Person/)).toHaveLength(3);
  expect(screen.getAllByRole('button', { name: 'Unfollow' })).toHaveLength(3);
  await view.unmount(); store.stop();
});


const flush = async () => { for (let i = 0; i < 20; i++) await Promise.resolve(); };
const pointer = (pointerType = 'touch', clientX = 0) => ({ pointerType, clientX, clientY: 0, pointerId: 1 });
async function loaded(...ids: number[]) {
  const fake = new DeferredFollowing();
  const store = profileStoreFor(fake);
  store.start(); fake.profileCalls[0].resolve(snapshot(...ids)); await flush();
  const view = await render(<ProfileContext.Provider value={store}><FollowingScreen /></ProfileContext.Provider>);
  await act(() => { fake.profileCalls.at(-1)!.resolve(snapshot(...ids)); });
  return { fake, store, ...view };
}
beforeEach(() => { jest.replaceProperty(Platform, 'OS', 'web'); });
afterEach(() => { jest.restoreAllMocks(); });

test('unfollow shares hidden styling, hover and focus reveal and rolls back in original order', async () => {
  const h = await loaded(3, 2, 1);
  const action = within(screen.getByTestId('following-person-tmdb:2')).getByRole('button', { name: 'Unfollow' });
  expect(action).toHaveStyle({ opacity: 0, pointerEvents: 'none', minHeight: 44 });
  expect(within(action).getByTestId('pill')).toHaveStyle({ borderWidth: 1, borderColor: '#1a1b1b', backgroundColor: 'transparent', borderRadius: 999, paddingVertical: 7, paddingHorizontal: 15 });
  await fireEvent(screen.getByText('Person 2'), 'pointerEnter', pointer('mouse'));
  expect(action).toHaveStyle({ opacity: 1 });
  await fireEvent(screen.getByText('Person 2'), 'pointerLeave', pointer('mouse'));
  expect(action).toHaveStyle({ opacity: 0 });
  await fireEvent(action, 'focus');
  // A preceding mouse hover keeps mouse modality; a keyboard-focused fresh row reveals.
  const keyboard = within(screen.getByTestId('following-person-tmdb:3')).getByRole('button');
  await fireEvent(keyboard, 'focus'); expect(keyboard).toHaveStyle({ opacity: 1 }); expect(within(keyboard).getByTestId('pill')).toHaveStyle({ borderColor: '#a97b26' });
  await fireEvent.press(keyboard);
  expect(screen.queryByText('Person 3')).toBeNull();
  await act(flush); h.fake.unfollowCalls[0].reject(new Error('lost response')); await act(flush);
  expect(screen.getAllByText(/Person/).map(n => n.props.children)).toEqual(['Person 3', 'Person 2', 'Person 1']);
  await h.unmount(); h.store.stop();
});

test('unfollow first hidden-action touch only reveals; second submits once and the empty list shows its hint', async () => {
  const h = await loaded(1);
  const button = screen.getByRole('button', { name: 'Unfollow' });
  await fireEvent(button, 'pointerDown', pointer()); await fireEvent(button, 'pointerUp', pointer()); await fireEvent.press(button);
  await act(flush); expect(h.fake.unfollowCalls).toHaveLength(0); expect(button).toHaveStyle({ opacity: 1 });
  await fireEvent(button, 'pointerDown', pointer()); await fireEvent(button, 'pointerUp', pointer()); await fireEvent.press(button);
  expect(screen.queryByText(/Person/)).toBeNull(); expect(screen.getByText('A list of cast & crew you follow')).toBeTruthy();
  await act(flush); expect(h.fake.unfollowCalls).toHaveLength(1);
  h.fake.unfollowCalls[0].resolve(); await act(flush); expect(screen.queryByRole('button')).toBeNull();
  expect(screen.getByText('A list of cast & crew you follow')).toBeTruthy();
  await h.unmount(); h.store.stop();
});

test('unfollow touch selection switches and cancelled or moved gestures never remove', async () => {
  const h = await loaded(2, 1);
  const first = screen.getByText('Person 2'), second = screen.getByText('Person 1');
  const a = within(screen.getByTestId('following-person-tmdb:2')).getByRole('button');
  const b = within(screen.getByTestId('following-person-tmdb:1')).getByRole('button');
  await fireEvent(first, 'pointerDown', pointer()); await fireEvent(first, 'pointerUp', pointer());
  expect(a).toHaveStyle({ opacity: 1 });
  await fireEvent(second, 'pointerDown', pointer()); await fireEvent(second, 'pointerUp', pointer());
  expect(a).toHaveStyle({ opacity: 0 }); expect(b).toHaveStyle({ opacity: 1 });
  for (const cancel of [true, false]) {
    await fireEvent(a, 'pointerDown', pointer());
    await fireEvent(a, cancel ? 'pointerCancel' : 'pointerMove', pointer('touch', 30));
    await fireEvent(a, 'pointerUp', pointer('touch', 30)); await fireEvent.press(a);
  }
  await act(flush); expect(h.fake.unfollowCalls).toHaveLength(0);
  await fireEvent(b, 'pointerDown', pointer()); await fireEvent(b, 'pointerUp', pointer()); await fireEvent.press(b);
  await act(flush); h.fake.unfollowCalls[0].reject(new Error('failed')); await act(flush);
  for (const button of screen.getAllByRole('button')) expect(button).toHaveStyle({ opacity: 0 });
  await h.unmount(); h.store.stop();
});

test('following refresh preserves touch selection while the same person remains', async () => {
  const h = await loaded(2, 1);
  const name = screen.getByText('Person 2');
  const button = within(screen.getByTestId('following-person-tmdb:2')).getByRole('button');
  await fireEvent(name, 'pointerDown', pointer()); await fireEvent(name, 'pointerUp', pointer());
  expect(button).toHaveStyle({ opacity: 1 });
  let refresh!: Promise<void>;
  await act(() => { refresh = h.store.refresh(); });
  expect(button).toHaveStyle({ opacity: 1 });
  await act(async () => { h.fake.profileCalls.at(-1)!.resolve(snapshot(2, 1)); await refresh; });
  expect(button).toHaveStyle({ opacity: 1 });
  await fireEvent(button, 'pointerDown', pointer()); await fireEvent(button, 'pointerUp', pointer()); await fireEvent.press(button);
  await act(flush); expect(h.fake.unfollowCalls).toHaveLength(1);
  await h.unmount(); h.store.stop();
});

test('pen first tap reveals, cancelled gestures do nothing, and second tap removes once', async () => {
  const h = await loaded(2, 1);
  const name = screen.getByText('Person 2');
  const button = within(screen.getByTestId('following-person-tmdb:2')).getByRole('button');
  await fireEvent(name, 'pointerDown', pointer('pen')); await fireEvent(name, 'pointerUp', pointer('pen'));
  expect(button).toHaveStyle({ opacity: 1 });
  await fireEvent(button, 'pointerDown', pointer('pen')); await fireEvent(button, 'pointerCancel', pointer('pen')); await fireEvent.press(button);
  await act(flush); expect(h.fake.unfollowCalls).toHaveLength(0);
  await fireEvent(button, 'pointerDown', pointer('pen')); await fireEvent(button, 'pointerMove', pointer('pen', 30)); await fireEvent(button, 'pointerUp', pointer('pen', 30)); await fireEvent.press(button);
  await act(flush); expect(h.fake.unfollowCalls).toHaveLength(0);
  await fireEvent(button, 'pointerDown', pointer('pen')); await fireEvent(button, 'pointerUp', pointer('pen')); await fireEvent.press(button);
  await act(flush); expect(h.fake.unfollowCalls).toHaveLength(1);
  await h.unmount(); h.store.stop();
});

import { act, fireEvent, render, screen, within } from '@testing-library/react-native';
import { Dimensions, StyleSheet } from 'react-native';
import { GetMovieDetails } from '../../../application/use-cases/get-movie-details';
import type { PersonSummary } from '../../../domain/people';
import type { WatchlistMovie, WatchlistSnapshot } from '../../../domain/watchlist';
import { DeferredFollowing, movie as candidate, person, profile, profileStoreFor } from '../../../test-utils/fakes/following';
import { castCredit, crewCredit, DeferredMovieDetails, movieDetails } from '../../../test-utils/fakes/movie-details';
import { MovieDetailsContext } from './MovieDetailsContext';
import { MovieDetailsModal } from './MovieDetailsModal';
import * as palette from './poster-palette';
import { ProfileContext } from './ProfileContext';
import * as strip from './ThemedStrip';
import * as pulse from './LoadingPulse';

const flush = async () => { for (let i = 0; i < 20; i++) await Promise.resolve(); };
const MOVIE = { id: 550, title: 'Bullet Train', releaseDate: '2022-08-03', overview: 'On a train.', posterImageUrl: 'https://image.tmdb.org/t/p/w500/x.jpg' };
const followed = (id: number): PersonSummary => ({ ...person(1000 + id), id });
const saved = (seen = false): WatchlistMovie => ({ ...candidate(77, '2022-08-03'), id: 550, seen });
const watchlist = (...movies: WatchlistMovie[]): WatchlistSnapshot => ({ movies, limit: 10 });
const CREDITS = [castCredit(1, 'Ladybug', 0), crewCredit(3, 'Writer'), castCredit(2, 'Prince', 1), crewCredit(3, 'Director'), castCredit(3, null, null)];

afterEach(() => { jest.restoreAllMocks(); });

async function setup({ following = [followed(3), followed(1)], list = watchlist(), poster = null as unknown }: { following?: PersonSummary[]; list?: WatchlistSnapshot; poster?: unknown } = {}) {
  const fake = new DeferredFollowing();
  const store = profileStoreFor(fake);
  store.start();
  fake.profileCalls[0].resolve(profile({ people: following, limit: 3 }, list));
  await act(flush);
  const details = new DeferredMovieDetails();
  const onClose = jest.fn();
  const view = await render(<ProfileContext.Provider value={store}>
    <MovieDetailsContext.Provider value={{ getMovieDetails: new GetMovieDetails(details) }}>
      <MovieDetailsModal movie={MOVIE} poster={poster} onClose={onClose} />
    </MovieDetailsContext.Provider>
  </ProfileContext.Provider>);
  const resolve = (credits = CREDITS) => act(async () => { details.calls[0].resolve(movieDetails(550, credits)); await flush(); });
  return { fake, store, details, onClose, view, resolve };
}
const dialog = () => screen.getByTestId('movie-details');
const panels = () => screen.queryAllByTestId(/^movie-details-panel-/, { includeHiddenElements: true });
/** The visible panel: the other is mounted but hidden. */
const panel = () => within(panels().find(node => !node.props['aria-hidden'])!);
const rowNames = () => panel().queryAllByTestId(/^credit-row-/).map(row => row.props.testID);
const button = (name: string) => screen.queryByRole('button', { name });

it('switches to CREW and back to CAST, with joined roles', async () => {
  const { details, resolve } = await setup();
  expect(details.calls.map(call => call.id)).toEqual([550]);
  expect(dialog().props['aria-label']).toBe('Bullet Train');
  await resolve();
  expect(panel().getByText('Prince')).toBeTruthy();
  expect(panel().getByText('Ladybug')).toBeTruthy();
  await fireEvent.press(screen.getByRole('tab', { name: 'CREW' }));
  expect(screen.getByRole('tab', { name: 'CREW' })).toBeSelected();
  expect(rowNames()).toEqual(['credit-row-crew-tmdb:1003']);
  expect(panel().getByText('Writer · Director')).toBeTruthy();
  await fireEvent.press(screen.getByRole('tab', { name: 'CAST' }));
  expect(rowNames()).toEqual(['credit-row-cast-tmdb:1001', 'credit-row-cast-tmdb:1003', 'credit-row-cast-tmdb:1002']);
});

it('renders no message or retry after a failure, and a blank empty tab', async () => {
  const failed = await setup();
  await act(async () => { failed.details.calls[0].reject(new Error('offline')); await flush(); });
  expect(screen.queryAllByTestId(/^credit-row-/, { includeHiddenElements: true })).toEqual([]);
  expect(screen.queryByRole('alert')).toBeNull();
  expect(button('Retry')).toBeNull();
  await failed.view.unmount();
  const empty = await setup({ following: [followed(9)] });
  await empty.resolve([castCredit(1, 'Ladybug', 0)]);
  await fireEvent.press(screen.getByRole('tab', { name: 'CREW' }));
  expect(panel().queryByText(/./)).toBeNull();
  expect(screen.queryByRole('progressbar')).toBeNull();
});

it('shows Add + and Seen? at once for an unsaved movie before details resolve', async () => {
  const { details } = await setup();
  expect(details.calls[0]).toBeDefined();
  expect(button('Add +')).toBeTruthy();
  expect(button('Seen?')).toBeTruthy();
});

it('Add keeps the action row', async () => {
  const { fake, onClose } = await setup();
  await fireEvent.press(button('Add +')!);
  expect(button('Added ✓')).toBeTruthy();
  expect(button('Seen?')).toBeTruthy();
  await act(flush);
  expect(fake.saveCalls[0].identity).toEqual({ id: 550, title: 'Bullet Train', releaseDate: '2022-08-03', posterImageUrl: MOVIE.posterImageUrl, overview: 'On a train.' });
  expect(fake.saveCalls[0].seen).toBe(false);
  // Details are still pending, and the movie is now saved: the row must stay.
  await act(async () => { fake.saveCalls[0].resolve(watchlist(saved())); await flush(); });
  expect(button('Added ✓')).toBeTruthy();
  expect(onClose).not.toHaveBeenCalled();
});

it('Seen? on an unsaved movie saves it as seen', async () => {
  const { fake } = await setup();
  await fireEvent.press(button('Seen?')!);
  await act(flush);
  expect(fake.saveCalls[0].seen).toBe(true);
  expect(button('Added ✓')).toBeTruthy();
  expect(button('Seen ✓')).toBeTruthy();
});

it('hides actions for a watchlist-only movie and while a saved movie waits for credits', async () => {
  const waiting = await setup({ list: watchlist(saved()) });
  expect(button('Added ✓')).toBeNull();
  expect(button('Seen?')).toBeNull();
  await waiting.resolve([castCredit(5, 'Unfollowed', 0)]);
  expect(button('Added ✓')).toBeNull();
  await waiting.view.unmount();
  const failed = await setup({ list: watchlist(saved()) });
  await act(async () => { failed.details.calls[0].reject(new Error('offline')); await flush(); });
  expect(button('Added ✓')).toBeNull();
});

it('shows Added and Seen ✓ for a saved followed movie and toggles them by id', async () => {
  const { fake, resolve, onClose } = await setup({ list: watchlist(saved(true)) });
  await resolve();
  expect(button('Added ✓')).toBeTruthy();
  for (const name of ['Added ✓', 'Seen ✓']) {
    expect(button(name)!.props.accessibilityRole).toBe('button');
    expect(StyleSheet.flatten(within(button(name)!).getByTestId('pill').props.style)).toMatchObject({ borderWidth: 1, backgroundColor: 'transparent' });
  }
  expect(screen.queryAllByText(/✔/)).toHaveLength(0);
  await fireEvent.press(button('Seen ✓')!);
  expect(button('Seen?')).toBeTruthy();
  expect(button('Added ✓')).toBeTruthy();
  await act(flush);
  expect(fake.setSeenCalls[0].identity).toEqual({ id: 550 });
  expect(fake.setSeenCalls[0].seen).toBe(false);
  await act(async () => { fake.setSeenCalls[0].resolve(); await flush(); });
  await fireEvent.press(button('Seen?')!);
  await act(flush);
  expect(fake.setSeenCalls[1]).toMatchObject({ identity: { id: 550 }, seen: true });
  await act(async () => { fake.setSeenCalls[1].resolve(); await flush(); });
  await fireEvent.press(button('Added ✓')!);
  await act(flush);
  expect(fake.removeCalls[0].identity).toEqual({ id: 550 });
  // Removed, the movie was saved at open but has a followed credit: Add + returns.
  expect(button('Add +')).toBeTruthy();
  expect(onClose).not.toHaveBeenCalled();
});

it('keeps each pressed action button mounted when its label changes, so keyboard focus stays on it', async () => {
  const { fake } = await setup();
  const add = button('Add +')!;
  const seen = button('Seen?')!;
  await fireEvent.press(add);
  await act(flush);
  // A remounted button would drop focus to the document body.
  expect(button('Added ✓')).toBe(add);
  expect(button('Seen?')).toBe(seen);
  await act(async () => { fake.saveCalls[0].resolve(watchlist(saved())); await flush(); });
  await fireEvent.press(seen);
  await act(flush);
  expect(button('Seen ✓')).toBe(seen);
  expect(button('Added ✓')).toBe(add);
});

it('hides Add + and Seen? when the watchlist is full and the movie is unsaved', async () => {
  const full = watchlist(...Array.from({ length: 10 }, (_, i): WatchlistMovie => ({ ...candidate(i + 1), id: i + 1, seen: false })));
  await setup({ list: full });
  expect(button('Add +')).toBeNull();
  expect(button('Seen?')).toBeNull();
});

it('backdrop press and onRequestClose call onClose; actions never do', async () => {
  const { onClose } = await setup();
  await fireEvent.press(button('Seen?')!);
  await fireEvent.press(screen.getByRole('tab', { name: 'CREW' }));
  expect(onClose).not.toHaveBeenCalled();
  await fireEvent.press(screen.getByLabelText('Close movie details', { includeHiddenElements: true }));
  expect(onClose).toHaveBeenCalledTimes(1);
  const modal = screen.container.queryAll(node => typeof node.type === 'string' && node.type.endsWith('Modal'))[0];
  await act(() => modal.props.onRequestClose());
  expect(onClose).toHaveBeenCalledTimes(2);
});

it('has a fixed size from the window and the list as its only scroller', async () => {
  const { resolve } = await setup();
  const before = StyleSheet.flatten(dialog().props.style);
  await resolve();
  const after = StyleSheet.flatten(dialog().props.style);
  expect(after).toMatchObject({ width: before.width, height: before.height, borderRadius: 6, overflow: 'hidden' });
  expect(typeof after.width).toBe('number');
  expect(typeof after.height).toBe('number');
});

it('shows 64 px avatars and no divider above the actions', async () => {
  const { resolve } = await setup();
  await resolve();
  const avatar = panel().getAllByLabelText(/ silhouette$/)[0];
  expect(StyleSheet.flatten(avatar.props.style)).toMatchObject({ width: 64, height: 64 });
  const actions = StyleSheet.flatten(button('Add +')!.parent!.props.style);
  expect(actions.borderTopWidth ?? 0).toBe(0);
});

it('dims the timeline behind it with a warm shade', async () => {
  await setup();
  const backdrop = screen.getByLabelText('Close movie details', { includeHiddenElements: true });
  expect(StyleSheet.flatten(backdrop.props.style)).toMatchObject({ backgroundColor: 'rgba(20, 17, 15, 0.45)' });
});

it('uses the fallback strip when the poster cannot be sampled', async () => {
  const sample = jest.spyOn(palette, 'samplePosterPalette').mockReturnValue(null);
  const drawn = jest.spyOn(strip, 'ThemedStrip');
  const element = { poster: true };
  await setup({ poster: element });
  expect(sample).toHaveBeenCalledWith(element);
  expect(drawn.mock.calls.at(-1)![0]).toEqual({ gradient: null });
});

it('draws the sampled palette as a gradient, sampled once', async () => {
  const colors = [{ hex: '#111111', area: 0.6 }, { hex: '#222222', area: 0.4 }];
  const sample = jest.spyOn(palette, 'samplePosterPalette').mockReturnValue(colors);
  const drawn = jest.spyOn(strip, 'ThemedStrip');
  const { resolve } = await setup({ poster: {} });
  await resolve();
  expect(sample).toHaveBeenCalledTimes(1);
  expect(drawn.mock.calls.at(-1)![0]).toEqual({ gradient: palette.posterGradient(colors) });
});

it('opens on CAST with only CAST and CREW tabs', async () => {
  const { resolve } = await setup();
  expect(screen.getAllByRole('tab').map(tab => tab.props['aria-label'] ?? tab.props.accessibilityLabel ?? within(tab).queryByText(/./)?.props.children)).toEqual(['CAST', 'CREW']);
  expect(screen.getByRole('tab', { name: 'CAST' })).toBeSelected();
  expect(screen.queryByRole('tab', { name: 'FOLLOWING' })).toBeNull();
  await resolve();
  // Followed people (3 then 1 in the profile) come first, in billing order: 1 then 3.
  expect(rowNames()).toEqual(['credit-row-cast-tmdb:1001', 'credit-row-cast-tmdb:1003', 'credit-row-cast-tmdb:1002']);
});

it('card is min(420, width - 48) wide', async () => {
  const window = Dimensions.get('window');
  const screenSize = Dimensions.get('screen');
  try {
    for (const [width, expected] of [[1000, 420], [360, 312]]) {
      await act(() => Dimensions.set({ window: { ...window, width }, screen: { ...screenSize, width } }));
      const { view } = await setup();
      expect(StyleSheet.flatten(dialog().props.style).width).toBe(expected);
      await view.unmount();
    }
  } finally {
    await act(() => Dimensions.set({ window, screen: screenSize }));
  }
});

const pictured = (id: number, order: number) => ({ ...castCredit(id, 'Role ' + id, order), profileImageUrl: 'https://image.test/' + id + '.jpg' });

it('shows the loading pulse until revealed', async () => {
  const { resolve } = await setup();
  expect(screen.getByRole('progressbar', { name: 'Loading people' })).toBeTruthy();
  await resolve([1, 2, 3, 4, 5].map(id => pictured(id, id)));
  // Rows are drawn beneath the pulse while the first four photos load.
  expect(panel().getAllByLabelText(/ profile$/)).toHaveLength(5);
  expect(screen.getByRole('progressbar')).toBeTruthy();
  const photos = panel().getAllByLabelText(/ profile$/);
  for (const photo of photos.slice(0, 3)) await fireEvent(photo, 'load');
  expect(screen.getByRole('progressbar')).toBeTruthy();
  await fireEvent(photos[3], 'error');
  expect(screen.queryByRole('progressbar')).toBeNull();
});

it('colours the pulse from the poster palette', async () => {
  const colors = [{ hex: '#111111', area: 0.6 }, { hex: '#222222', area: 0.4 }];
  jest.spyOn(palette, 'samplePosterPalette').mockReturnValue(colors);
  const drawn = jest.spyOn(pulse, 'LoadingPulse');
  await setup({ poster: {} });
  expect(drawn.mock.calls.at(-1)![0]).toEqual({ colors: ['#111111', '#222222'] });
});

it('mounts both panels once loaded, the inactive one hidden', async () => {
  const { resolve } = await setup();
  expect(panels()).toEqual([]);
  await resolve();
  const [cast, crew] = panels();
  expect(cast.props.nativeID).toBe('movie-details-panel-cast');
  expect(crew.props.nativeID).toBe('movie-details-panel-crew');
  expect(cast.props['aria-hidden']).toBeFalsy();
  expect(crew.props['aria-hidden']).toBe(true);
  expect(crew.props.pointerEvents).toBe('none');
  expect(crew.props.tabIndex).toBe(-1);
  expect(StyleSheet.flatten(crew.props.style)).toMatchObject({ position: 'absolute', opacity: 0 });
  // The hidden panel's rows are already drawn.
  expect(within(crew).queryAllByTestId(/^credit-row-crew-/, { includeHiddenElements: true })).toHaveLength(1);
  await fireEvent.press(screen.getByRole('tab', { name: 'CREW' }));
  expect(panels()[0].props['aria-hidden']).toBe(true);
  expect(panels()[1].props['aria-hidden']).toBeFalsy();
});

it('hides the pulse at once on failure and leaves the list blank', async () => {
  const { details } = await setup();
  expect(screen.getByRole('progressbar')).toBeTruthy();
  await act(async () => { details.calls[0].reject(new Error('offline')); await flush(); });
  expect(screen.queryByTestId('movie-details-loading', { includeHiddenElements: true })).toBeNull();
  expect(panels()).toEqual([]);
});

it('switching tabs keeps each panel\'s rows', async () => {
  const { resolve } = await setup();
  await resolve();
  const castRow = screen.getByTestId('credit-row-cast-tmdb:1001');
  const crewRow = screen.getByTestId('credit-row-crew-tmdb:1003', { includeHiddenElements: true });
  await fireEvent.press(screen.getByRole('tab', { name: 'CREW' }));
  expect(screen.getByTestId('credit-row-crew-tmdb:1003')).toBe(crewRow);
  await fireEvent.press(screen.getByRole('tab', { name: 'CAST' }));
  expect(screen.getByTestId('credit-row-cast-tmdb:1001')).toBe(castRow);
});

it('dresses the card quietly: small radius, soft shadow, warm backdrop', async () => {
  await setup();
  expect(StyleSheet.flatten(dialog().props.style)).toMatchObject({ borderRadius: 6, boxShadow: '0 24px 70px rgba(0, 0, 0, 0.35)' });
  expect(StyleSheet.flatten(screen.getByLabelText('Close movie details', { includeHiddenElements: true }).props.style)).toMatchObject({ backgroundColor: 'rgba(20, 17, 15, 0.45)' });
});

it('every action keeps a 44px hit area around its pill', async () => {
  await setup();
  for (const name of ['Add +', 'Seen?']) {
    expect(StyleSheet.flatten(button(name)!.props.style).minHeight).toBe(44);
    expect(StyleSheet.flatten(within(button(name)!).getByTestId('pill').props.style)).toMatchObject({ backgroundColor: '#1a1b1b', borderRadius: 999 });
  }
});

it('a keyboard-focused action shows a gold border, and loses it on blur', async () => {
  await setup();
  const seen = button('Seen?')!;
  await fireEvent(seen, 'focus');
  expect(StyleSheet.flatten(within(seen).getByTestId('pill').props.style)).toMatchObject({ borderColor: '#a97b26', borderWidth: 2 });
  expect(StyleSheet.flatten(within(button('Add +')!).getByTestId('pill').props.style)).toMatchObject({ borderWidth: 1 });
  await fireEvent(seen, 'blur');
  expect(StyleSheet.flatten(within(seen).getByTestId('pill').props.style)).toMatchObject({ borderWidth: 1 });
});

it('on a 1000px tall window shows 3.6 credit rows, dividers included, so a cut-off row hints at scrolling', async () => {
  const window = Dimensions.get('window');
  const screenSize = Dimensions.get('screen');
  try {
    await act(() => Dimensions.set({ window: { ...window, height: 1000 }, screen: { ...screenSize, height: 1000 } }));
    await setup();
    expect(StyleSheet.flatten(dialog().props.style).height).toBeCloseTo(48 + 56 + 16 + 3.6 * 85 + 76, 5);
  } finally {
    await act(() => Dimensions.set({ window, screen: screenSize }));
  }
});

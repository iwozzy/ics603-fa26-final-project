import { act, fireEvent, screen, within } from '@testing-library/react-native';
import type { ComponentRef } from 'react';
import { Dimensions, FlatList, StyleSheet, TextInput, type View, type NativeScrollEvent, type NativeSyntheticEvent } from 'react-native';
import { fonts } from './typography';
import * as viewportModule from './useTimelineViewport';
import { renderTimeline } from '../../../test-utils/renderTimeline';
import * as listModule from './TimelineList';
import TimelineScreen from './TimelineScreen';

let mockFocused = true;
jest.mock('expo-router', () => ({
  useFocusEffect: (effect: () => void | (() => void)) => {
    const React = jest.requireActual<typeof import('react')>('react');
    const focused = mockFocused;
    React.useEffect(() => { if (focused) return effect(); }, [effect, focused]);
  },
}));
beforeEach(() => { mockFocused = true; });
afterEach(() => jest.restoreAllMocks());
const movie = { id: 13, title: 'A movie', releaseDate: '2022-08-03', overview: null, posterImageUrl: null };
const page = { items: [movie], olderCursor: null, newerCursor: 'future', asOf: '2026-11-26', anchorIndex: null };

test.each(['loading', 'error'])('%s leaves the timeline content blank', async phase => {
  const { repository } = await renderTimeline();
  if (phase === 'error') await act(() => repository.calls[0].reject(new Error('offline')));
  // The search field sits above the list; the timeline region itself stays blank.
  const timeline = within(screen.getByTestId('timeline-gestures'));
  expect(timeline.queryByRole('progressbar')).toBeNull();
  expect(timeline.queryByRole('button')).toBeNull();
  expect(timeline.queryByText(/./)).toBeNull();
  expect(screen.queryByTestId('timeline-search-spinner', { includeHiddenElements: true })).toBeNull();
});

const hint = 'A timeline of movies from the cast & crew you follow';
const timeline = () => within(screen.getByTestId('timeline-gestures'));

test('an empty timeline shows a faint hint and nothing else', async () => {
  const { repository } = await renderTimeline();
  await act(() => repository.calls[0].resolve({ ...page, items: [] }));
  expect(timeline().getByText(hint)).toBeTruthy();
  expect(timeline().queryByRole('button')).toBeNull();
  expect(timeline().queryByRole('progressbar')).toBeNull();
});

test('the hint stays through a tab-return reload and a failed refresh', async () => {
  const { repository, view } = await renderTimeline();
  await act(() => repository.calls[0].resolve({ ...page, items: [] }));
  mockFocused = false;
  await view.rerender(<TimelineScreen />);
  mockFocused = true;
  await view.rerender(<TimelineScreen />);
  expect(repository.calls).toHaveLength(2);
  expect(timeline().getByText(hint)).toBeTruthy();
  await act(() => repository.calls[1].reject(new Error('offline')));
  expect(timeline().getByText(hint)).toBeTruthy();
});

test('a storyline search with no matches stays blank; the clear-back reload shows the hint once it lands empty', async () => {
  const { repository, store } = await renderTimeline();
  await act(() => repository.calls[0].resolve(page));
  await act(() => { store.setDraft('zzz'); void store.submit(); });
  await act(() => repository.calls.at(-1)!.resolve({ ...page, items: [] }));
  expect(timeline().queryByText(hint)).toBeNull();
  await fireEvent.press(screen.getByRole('button', { name: 'Clear search' }));
  expect(repository.calls.at(-1)!.query).toEqual({ mode: 'initial' });
  expect(timeline().queryByText(hint)).toBeNull();
  await act(() => repository.calls.at(-1)!.resolve({ ...page, items: [] }));
  expect(timeline().getByText(hint)).toBeTruthy();
});

test('a search from an empty timeline hides the hint while it runs and when it matches nothing', async () => {
  const { repository, store } = await renderTimeline();
  await act(() => repository.calls[0].resolve({ ...page, items: [] }));
  await act(() => { store.setDraft('zzz'); void store.submit(); });
  expect(timeline().queryByText(hint)).toBeNull();
  await act(() => repository.calls.at(-1)!.resolve({ ...page, items: [] }));
  expect(timeline().queryByText(hint)).toBeNull();
});

test.each([{ items: [] }, { items: [movie] }])('mount callbacks are passive and a top drag pages once for %j', async ({ items }) => {
  const listRender = jest.spyOn(FlatList.prototype, 'render');
  const { repository } = await renderTimeline();
  await act(() => repository.calls[0].resolve({ ...page, items }));
  const mountedList = listRender.mock.contexts[0] as FlatList;
  await act(() => mountedList.props.onStartReached!({ distanceFromStart: 0 }));
  expect(repository.calls.map(call => call.query)).toEqual([{ mode: 'initial' }]);
  const list = screen.getByTestId('timeline-gestures');
  await fireEvent(list, 'touchStart', { nativeEvent: { pageY: 40 } });
  await fireEvent(list, 'touchMove', { nativeEvent: { pageY: 80 } });
  expect(repository.calls.map(call => call.query)).toEqual([
    { mode: 'initial' }, { mode: 'page', direction: 'newer', cursor: 'future' },
  ]);
  await act(() => repository.calls[1].reject(new Error('offline')));
  await fireEvent(list, 'touchMove', { nativeEvent: { pageY: 100 } });
  expect(repository.calls).toHaveLength(2);
  await fireEvent(list, 'touchMove', { nativeEvent: { pageY: 60 } });
  await fireEvent(list, 'touchMove', { nativeEvent: { pageY: 100 } });
  expect(repository.calls).toHaveLength(3);
});

test('each focus enters once and discarded guest and focus callbacks cannot move a shared movie', async () => {
  const renderList = jest.spyOn(listModule, 'TimelineList');
  const { repository, sessions, store, view } = await renderTimeline();
  await act(() => repository.calls[0].resolve(page));
  const oldGuest = renderList.mock.calls.at(-1)![0];
  await act(() => sessions.createGuest());
  await act(() => repository.calls[1].resolve(page));
  const anchor = { id: 13, releaseDate: '2022-08-03', offset: -17 };
  await act(() => oldGuest.onAnchor(anchor, true));
  expect(store.getSnapshot().anchor).toBeNull();
  const current = renderList.mock.calls.at(-1)![0];
  await act(() => current.onAnchor(anchor, false));
  const leave = jest.spyOn(store, 'leave');
  mockFocused = false;
  await view.rerender(<TimelineScreen />);
  expect(leave).toHaveBeenCalledTimes(1);
  mockFocused = true;
  await view.rerender(<TimelineScreen />);
  expect(repository.calls.map(call => call.query)).toEqual([
    { mode: 'initial' }, { mode: 'initial' }, { mode: 'anchor', anchor: { id: 13, releaseDate: '2022-08-03' } },
  ]);
  await act(() => current.onAnchor({ ...anchor, offset: -90 }, true));
  expect(repository.calls[2].signal.aborted).toBe(false);
  expect(store.getSnapshot().anchor).toEqual(anchor);
});

test('route return keeps the mounted list and cached movie while refresh is pending', async () => {
  const listRender = jest.spyOn(FlatList.prototype, 'render');
  const renderList = jest.spyOn(listModule, 'TimelineList');
  const { repository, store, sessions, view } = await renderTimeline();
  await act(() => repository.calls[0].resolve(page));
  const mountedList = listRender.mock.contexts.at(-1);
  const anchor = { id: movie.id, releaseDate: movie.releaseDate, offset: -17 };
  await act(() => store.rememberAnchor(anchor));

  mockFocused = false;
  await view.rerender(<TimelineScreen />);
  expect(screen.getByRole('header', { name: movie.title })).toBeTruthy();
  const inactive = renderList.mock.calls.at(-1)![0];
  await act(() => inactive.onAnchor({ ...anchor, offset: -90 }, true));
  await act(() => inactive.onLoad('newer'));
  expect(store.getSnapshot().anchor).toEqual(anchor);
  expect(repository.calls).toHaveLength(1);

  mockFocused = true;
  await view.rerender(<TimelineScreen />);
  expect(repository.calls[1].query).toEqual({ mode: 'anchor', anchor: { id: movie.id, releaseDate: movie.releaseDate } });
  expect(store.getSnapshot().phase).toBe('loading');
  expect(screen.getByRole('header', { name: movie.title })).toBeTruthy();
  expect(listRender.mock.contexts.at(-1)).toBe(mountedList);
  await act(() => inactive.onAnchor({ ...anchor, offset: -90 }, true));
  expect(store.getSnapshot().anchor).toEqual(anchor);
  expect(repository.calls[1].signal.aborted).toBe(false);

  await act(() => repository.calls[1].resolve(page));
  expect(listRender.mock.contexts.at(-1)).toBe(mountedList);
  await act(() => sessions.createGuest());
  expect(listRender.mock.contexts.at(-1)).not.toBe(mountedList);
  expect(screen.queryByRole('header', { name: movie.title })).toBeNull();
});

test('reentry seeks the retained movie even when it lies far beyond the first virtualized batch', async () => {
  const scrollToIndex = jest.spyOn(FlatList.prototype, 'scrollToIndex');
  const { repository, store, view } = await renderTimeline();
  const items = Array.from({ length: 200 }, (_, index) => ({ ...movie, id: index + 1, title: 'Film ' + (index + 1) }));
  await act(() => repository.calls[0].resolve({ ...page, items }));
  await act(() => store.rememberAnchor({ releaseDate: movie.releaseDate, id: 41, offset: -13 }));
  mockFocused = false;
  await view.rerender(<TimelineScreen />);
  mockFocused = true;
  await view.rerender(<TimelineScreen />);
  // The native test host does not execute scrolling or measure row positions.
  // Movie 41 is index 159 in the store's descending-ID order.
  expect(scrollToIndex).toHaveBeenCalledWith({ index: 159, animated: false });
  expect(repository.calls[1].query).toEqual({ mode: 'anchor', anchor: { id: 41, releaseDate: movie.releaseDate } });
});

test('returning accepts a fresh edge gesture even when its cursor was latched on the previous visit', async () => {
  const { repository, view } = await renderTimeline();
  await act(() => repository.calls[0].resolve(page));
  const region = screen.getByTestId('timeline-gestures');
  await fireEvent(region, 'touchStart', { nativeEvent: { pageY: 50 } });
  await fireEvent(region, 'touchMove', { nativeEvent: { pageY: 70 } });
  await act(() => repository.calls[1].resolve(page));

  mockFocused = false;
  await view.rerender(<TimelineScreen />);
  mockFocused = true;
  await view.rerender(<TimelineScreen />);
  await act(() => repository.calls[2].resolve(page));
  await fireEvent(screen.getByTestId('timeline-gestures'), 'touchStart', { nativeEvent: { pageY: 50 } });
  await fireEvent(screen.getByTestId('timeline-gestures'), 'touchMove', { nativeEvent: { pageY: 70 } });
  expect(repository.calls).toHaveLength(4);
  expect(repository.calls[3].query).toEqual({ mode: 'page', direction: 'newer', cursor: 'future' });
});

test.each(['current', 'queued'])('a %s touch move from a previous visit cannot page after returning', async delivery => {
  const { repository, view } = await renderTimeline();
  await act(() => repository.calls[0].resolve(page));
  const region = screen.getByTestId('timeline-gestures');
  const oldMove = region.props.onTouchMove as (event: { nativeEvent: { pageY: number } }) => void;
  await fireEvent(region, 'touchStart', { nativeEvent: { pageY: 50 } });
  mockFocused = false;
  await view.rerender(<TimelineScreen />);
  mockFocused = true;
  await view.rerender(<TimelineScreen />);
  await act(() => repository.calls[1].resolve(page));

  if (delivery === 'queued') await act(() => oldMove({ nativeEvent: { pageY: 70 } }));
  else await fireEvent(screen.getByTestId('timeline-gestures'), 'touchMove', { nativeEvent: { pageY: 70 } });
  expect(repository.calls).toHaveLength(2);

  await fireEvent(screen.getByTestId('timeline-gestures'), 'touchStart', { nativeEvent: { pageY: 50 } });
  await fireEvent(screen.getByTestId('timeline-gestures'), 'touchMove', { nativeEvent: { pageY: 70 } });
  expect(repository.calls).toHaveLength(3);
  expect(repository.calls[2].query).toEqual({ mode: 'page', direction: 'newer', cursor: 'future' });
});

test('layout of an accepted short newer page cannot consume another cursor without fresh intent', async () => {
  const listRender = jest.spyOn(FlatList.prototype, 'render');
  const { repository } = await renderTimeline();
  await act(() => repository.calls[0].resolve({ ...page, items: [] }));
  const region = screen.getByTestId('timeline-gestures');
  await fireEvent(region, 'touchStart', { nativeEvent: { pageY: 50 } });
  await fireEvent(region, 'touchMove', { nativeEvent: { pageY: 70 } });
  await act(() => repository.calls[1].resolve({ ...page, newerCursor: 'next' }));
  const list = listRender.mock.contexts.at(-1) as FlatList;
  await act(() => list.props.onStartReached!({ distanceFromStart: 0 }));
  expect(repository.calls).toHaveLength(2);
});


function scrollEvent(y: number, height: number, content: number) {
  return { nativeEvent: { contentOffset: { y }, layoutMeasurement: { height }, contentSize: { height: content } } } as NativeSyntheticEvent<NativeScrollEvent>;
}

test.each(['touch', 'scroll'])('opposite %s intent reopens a failed edge when slight overflow cannot leave its threshold', async input => {
  const listRender = jest.spyOn(FlatList.prototype, 'render');
  const { repository } = await renderTimeline();
  await act(() => repository.calls[0].resolve(page));
  const list = listRender.mock.contexts.at(-1) as FlatList;
  await act(() => list.props.onScroll!(scrollEvent(0, 800, 850)));
  const region = screen.getByTestId('timeline-gestures');
  await fireEvent(region, 'touchStart', { nativeEvent: { pageY: 40 } });
  await fireEvent(region, 'touchMove', { nativeEvent: { pageY: 80 } });
  await act(() => repository.calls[1].reject(new Error('offline')));
  await fireEvent(region, 'touchMove', { nativeEvent: { pageY: 120 } });
  expect(repository.calls).toHaveLength(2);
  if (input === 'touch') {
    await fireEvent(region, 'touchMove', { nativeEvent: { pageY: 60 } });
    await fireEvent(region, 'touchMove', { nativeEvent: { pageY: 100 } });
  } else {
    await act(() => list.props.onScroll!(scrollEvent(50, 800, 850)));
    await act(() => list.props.onScroll!(scrollEvent(0, 800, 850)));
  }
  expect(repository.calls.map(call => call.query)).toEqual([
    { mode: 'initial' }, { mode: 'page', direction: 'newer', cursor: 'future' }, { mode: 'page', direction: 'newer', cursor: 'future' },
  ]);
});

test('real movement into a virtualized gap cancels the old refresh and settles at the later measured movie', async () => {
  jest.useFakeTimers();
  try {
    const viewportRender = jest.spyOn(viewportModule, 'useTimelineViewport');
    const listRender = jest.spyOn(FlatList.prototype, 'render');
    const { repository, store, view } = await renderTimeline();
    const next = { ...movie, id: 12 };
    await act(() => repository.calls[0].resolve({ ...page, items: [movie, next] }));
    await act(() => store.rememberAnchor({ id: movie.id, releaseDate: movie.releaseDate, offset: -10 }));
    mockFocused = false;
    await view.rerender(<TimelineScreen />);
    mockFocused = true;
    await view.rerender(<TimelineScreen />);
    expect(repository.calls[1].signal.aborted).toBe(false);
    const list = listRender.mock.contexts.at(-1) as FlatList;
    const region = screen.getByTestId('timeline-gestures');
    await fireEvent(region, 'touchStart', { nativeEvent: { pageY: 80 } });
    await fireEvent(region, 'touchMove', { nativeEvent: { pageY: 40 } });
    await act(() => list.props.onScroll!(scrollEvent(460, 400, 2000)));
    expect(repository.calls[1].signal.aborted).toBe(true);
    expect(store.getSnapshot().anchor).toBeNull();
    await act(() => jest.advanceTimersByTime(250));
    expect(repository.calls).toHaveLength(2);
    const viewport = viewportRender.mock.results.at(-1)!.value;
    const box = (top: number, height: number) => ({ getBoundingClientRect: () => ({ top, height }) }) as unknown as ComponentRef<typeof View>;
    viewport.viewportRef.current = box(20, 400);
    viewport.setRow(next.id, box(-8, 160));
    await act(() => list.props.onContentSizeChange!(600, 2000));
    await act(() => jest.advanceTimersByTime(250));
    expect(repository.calls.map(call => call.query)).toEqual([
      { mode: 'initial' }, { mode: 'anchor', anchor: { id: movie.id, releaseDate: movie.releaseDate } },
      { mode: 'anchor', anchor: { id: next.id, releaseDate: next.releaseDate } },
    ]);
  } finally { jest.useRealTimers(); }
});

describe('storyline search field', () => {
  const found = { id: 21, title: 'Found movie', releaseDate: '1979-05-25', overview: null, posterImageUrl: null };

  async function ready() {
    const rendered = await renderTimeline();
    await act(() => rendered.repository.calls[0].resolve(page));
    return rendered;
  }

  test('renders_field_with_placeholder_and_labels', async () => {
    await ready();
    const input = screen.getByLabelText('Search timeline');
    expect(input.props.placeholder).toBe('Search for movies by storyline');
    expect(input.props.maxLength).toBe(500);
    expect(input.props.returnKeyType).toBe('search');
    expect(screen.getByRole('button', { name: 'Search' })).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Clear search' })).toBeNull();
    // The storyline field keeps its rounded outline: on phones it floats over posters.
    expect(StyleSheet.flatten(screen.getByTestId('timeline-search-field').props.style)).toMatchObject({ borderWidth: 2, borderRadius: 16 });
    expect(StyleSheet.flatten(input.props.style)).toMatchObject({ fontFamily: fonts.sans, fontSize: 16 });
  });

  test('enter_and_button_submit_but_ime_composition_does_not', async () => {
    const { repository } = await ready();
    const input = screen.getByLabelText('Search timeline');
    await fireEvent.changeText(input, 'alien');
    for (const nativeEvent of [{ isComposing: true }, { keyCode: 229 }]) await fireEvent(input, 'submitEditing', { nativeEvent });
    expect(repository.calls).toHaveLength(1);
    await fireEvent(input, 'submitEditing', { nativeEvent: {} });
    expect(repository.calls.at(-1)!.query).toEqual({ mode: 'initial', q: 'alien' });
    await act(() => repository.calls.at(-1)!.resolve({ ...page, items: [found] }));
    await fireEvent.changeText(input, 'pilot');
    await fireEvent.press(screen.getByRole('button', { name: 'Search' }));
    expect(repository.calls.at(-1)!.query).toEqual({ mode: 'initial', q: 'pilot' });
    expect(repository.calls).toHaveLength(3);
  });

  test('button_shows_spinner_and_is_disabled_only_while_searching', async () => {
    const { repository } = await ready();
    const button = () => screen.getByRole('button', { name: 'Search' });
    expect(button()).not.toBeDisabled();
    expect(screen.queryByTestId('timeline-search-spinner', { includeHiddenElements: true })).toBeNull();
    await fireEvent.changeText(screen.getByLabelText('Search timeline'), 'alien');
    await fireEvent.press(button());
    expect(button()).toBeDisabled();
    expect(screen.getByTestId('timeline-search-spinner', { includeHiddenElements: true })).toBeTruthy();
    await act(() => repository.calls.at(-1)!.resolve({ ...page, items: [found] }));
    expect(button()).not.toBeDisabled();
    expect(screen.queryByTestId('timeline-search-spinner', { includeHiddenElements: true })).toBeNull();
    await fireEvent.press(screen.getByRole('button', { name: 'Clear search' }));
    expect(repository.calls.at(-1)!.query).toEqual({ mode: 'initial' });
    expect(button()).not.toBeDisabled();
    expect(screen.queryByTestId('timeline-search-spinner', { includeHiddenElements: true })).toBeNull();
  });

  test('clear_button_visible_only_with_text_and_clears_and_refocuses', async () => {
    const { repository, store } = await ready();
    const input = screen.getByLabelText('Search timeline');
    await fireEvent.changeText(input, 'alien');
    await fireEvent(input, 'submitEditing', { nativeEvent: {} });
    await act(() => repository.calls.at(-1)!.resolve({ ...page, items: [found] }));
    const focus = jest.spyOn(TextInput.prototype, 'focus');
    await fireEvent.press(screen.getByRole('button', { name: 'Clear search' }));
    expect(screen.getByLabelText('Search timeline').props.value).toBe('');
    expect(store.getSnapshot().activeQuery).toBeNull();
    expect(repository.calls.at(-1)!.query).toEqual({ mode: 'initial' });
    expect(screen.queryByRole('button', { name: 'Clear search' })).toBeNull();
    expect(focus).toHaveBeenCalled();
  });

  test('typing_does_not_request', async () => {
    const { repository } = await ready();
    await fireEvent.changeText(screen.getByLabelText('Search timeline'), 'a pilot trains a team');
    expect(repository.calls).toHaveLength(1);
    expect(screen.getByRole('button', { name: 'Clear search' })).toBeTruthy();
  });

  test('results_scroll_list_to_top', async () => {
    const scrollToOffset = jest.spyOn(FlatList.prototype, 'scrollToOffset');
    const { repository } = await ready();
    scrollToOffset.mockClear();
    const input = screen.getByLabelText('Search timeline');
    await fireEvent.changeText(input, 'alien');
    await fireEvent(input, 'submitEditing', { nativeEvent: {} });
    expect(scrollToOffset).not.toHaveBeenCalled();
    await act(() => repository.calls.at(-1)!.resolve({ ...page, items: [found], olderCursor: 'older' }));
    expect(scrollToOffset).toHaveBeenCalledWith({ offset: 0, animated: false });
    scrollToOffset.mockClear();
    const list = screen.getByTestId('timeline-gestures');
    await fireEvent(list, 'touchStart', { nativeEvent: { pageY: 80 } });
    await fireEvent(list, 'touchMove', { nativeEvent: { pageY: 40 } });
    const paging = repository.calls.at(-1)!;
    expect(paging.query).toEqual({ mode: 'page', direction: 'older', cursor: 'older', q: 'alien' });
    await act(() => paging.resolve({ ...page, items: [{ ...found, id: 22, releaseDate: '1970-01-01' }], newerCursor: null }));
    expect(scrollToOffset).not.toHaveBeenCalledWith({ offset: 0, animated: false });
  });
  test('field_is_narrower_and_clear_button_has_no_background', async () => {
    await ready();
    expect(StyleSheet.flatten(screen.getByTestId('timeline-search-field').props.style).maxWidth).toBe(360);
    await fireEvent.changeText(screen.getByLabelText('Search timeline'), 'alien');
    const clear = StyleSheet.flatten(screen.getByRole('button', { name: 'Clear search' }).props.style);
    expect(clear.backgroundColor).toBeUndefined();
  });

  test('wide_layout_never_collapses_the_field', async () => {
    await ready();
    expect(screen.queryByRole('button', { name: 'Open search' })).toBeNull();
    expect(StyleSheet.flatten(screen.getByTestId('timeline-search-bar').props.style).position).not.toBe('absolute');
    const input = screen.getByLabelText('Search timeline');
    await fireEvent(input, 'focus');
    await fireEvent(input, 'blur');
    await act(() => new Promise(resolve => setTimeout(resolve, 10)));
    expect(screen.getByLabelText('Search timeline')).toBeTruthy();
  });
});

describe('storyline search in the narrow layout', () => {
  const window = Dimensions.get('window');
  const screenSize = Dimensions.get('screen');
  const found = { id: 21, title: 'Found movie', releaseDate: '1979-05-25', overview: null, posterImageUrl: null };
  const settle = () => act(() => new Promise(resolve => setTimeout(resolve, 10)));

  beforeEach(async () => {
    await act(() => Dimensions.set({ window: { ...window, width: 390 }, screen: { ...screenSize, width: 390 } }));
  });
  afterEach(async () => {
    await act(() => Dimensions.set({ window, screen: screenSize }));
  });

  async function ready() {
    const rendered = await renderTimeline();
    await act(() => rendered.repository.calls[0].resolve(page));
    return rendered;
  }

  async function reveal() {
    const focus = jest.spyOn(TextInput.prototype, 'focus');
    await fireEvent.press(screen.getByRole('button', { name: 'Open search' }));
    const input = screen.getByLabelText('Search timeline');
    expect(focus).toHaveBeenCalled();
    focus.mockRestore();
    await fireEvent(input, 'focus');
    return input;
  }

  test('floats_over_the_list_without_taking_its_space_or_its_touches', async () => {
    await ready();
    const bar = screen.getByTestId('timeline-search-bar');
    expect(StyleSheet.flatten(bar.props.style)).toMatchObject({ position: 'absolute', top: 0, left: 0, right: 0, pointerEvents: 'box-none' });
    await reveal();
    expect(StyleSheet.flatten(screen.getByTestId('timeline-search-bar').props.style).position).toBe('absolute');
  });

  test('collapsed_button_is_smaller_and_grows_to_full_size_when_revealed', async () => {
    await ready();
    const button = () => StyleSheet.flatten(screen.getByRole('button', { name: /^(Open search|Search)$/ }).props.style);
    expect(button()).toMatchObject({ width: 32, height: 32 });
    await reveal();
    await act(() => new Promise(resolve => setTimeout(resolve, 400)));
    expect(button()).toMatchObject({ width: 40, height: 40 });
  });

  test('shadows_appear_only_once_the_animation_rests', async () => {
    await ready();
    const shadow = (testID: string) => StyleSheet.flatten(screen.getByTestId(testID).props.style).boxShadow;
    const button = () => StyleSheet.flatten(screen.getByRole('button', { name: /^(Open search|Search)$/ }).props.style).boxShadow;
    expect(button()).toBeDefined();
    await fireEvent.press(screen.getByRole('button', { name: 'Open search' }));
    expect(shadow('timeline-search-field')).toBeUndefined();
    expect(button()).toBeUndefined();
    await act(() => new Promise(resolve => setTimeout(resolve, 400)));
    expect(shadow('timeline-search-field')).toBeDefined();
    expect(button()).toBeUndefined();
  });

  test('starts_as_only_the_search_icon', async () => {
    await ready();
    expect(screen.getByRole('button', { name: 'Open search' })).toBeTruthy();
    expect(screen.queryByLabelText('Search timeline')).toBeNull();
    expect(screen.queryByRole('button', { name: 'Search' })).toBeNull();
  });

  test('icon_reveals_and_focuses_the_field_then_searches_once_revealed', async () => {
    const { repository } = await ready();
    const input = await reveal();
    expect(repository.calls).toHaveLength(1);
    expect(screen.queryByRole('button', { name: 'Open search' })).toBeNull();
    await fireEvent.changeText(input, 'alien');
    await fireEvent.press(screen.getByRole('button', { name: 'Search' }));
    expect(repository.calls.at(-1)!.query).toEqual({ mode: 'initial', q: 'alien' });
  });

  test('the_input_losing_focus_hides_it_and_keeps_its_text', async () => {
    const { repository } = await ready();
    const input = await reveal();
    await fireEvent.changeText(input, 'alien');
    await fireEvent(input, 'blur');
    await settle();
    expect(screen.queryByLabelText('Search timeline')).toBeNull();
    expect(screen.getByRole('button', { name: 'Open search' })).toBeTruthy();
    expect(repository.calls).toHaveLength(1);
    await reveal();
    expect(screen.getByLabelText('Search timeline').props.value).toBe('alien');
  });

  test('pressing_clear_or_search_keeps_it_revealed', async () => {
    const { repository } = await ready();
    const input = await reveal();
    await fireEvent.changeText(input, 'alien');
    await fireEvent.press(screen.getByRole('button', { name: 'Search' }));
    await act(() => repository.calls.at(-1)!.resolve({ ...page, items: [found] }));
    await fireEvent.press(screen.getByRole('button', { name: 'Clear search' }));
    await settle();
    expect(screen.getByLabelText('Search timeline').props.value).toBe('');
    expect(screen.queryByRole('button', { name: 'Open search' })).toBeNull();
  });

  test('a_hidden_field_keeps_its_search_and_the_icon_still_reveals_while_loading', async () => {
    const { repository, store } = await ready();
    const input = await reveal();
    await fireEvent.changeText(input, 'alien');
    await fireEvent(input, 'submitEditing', { nativeEvent: {} });
    await fireEvent(input, 'blur');
    await settle();
    const icon = screen.getByRole('button', { name: 'Open search' });
    expect(icon).not.toBeDisabled();
    expect(screen.getByTestId('timeline-search-spinner', { includeHiddenElements: true })).toBeTruthy();
    await act(() => repository.calls.at(-1)!.resolve({ ...page, items: [found] }));
    expect(store.getSnapshot().activeQuery).toBe('alien');
    await reveal();
    expect(screen.getByLabelText('Search timeline').props.value).toBe('alien');
  });
});

test('programmatic scroll to the top after a search does not page in newer movies', async () => {
  const listRender = jest.spyOn(FlatList.prototype, 'render');
  const { repository } = await renderTimeline();
  await act(() => repository.calls[0].resolve({ ...page, newerCursor: null }));
  const scrollTo = async (y: number) => {
    const list = listRender.mock.contexts.at(-1) as FlatList;
    await act(() => list.props.onScroll!({
      nativeEvent: { contentOffset: { x: 0, y }, layoutMeasurement: { width: 800, height: 600 }, contentSize: { width: 800, height: 4000 } },
    } as NativeSyntheticEvent<NativeScrollEvent>));
  };
  await scrollTo(900);
  const input = screen.getByLabelText('Search timeline');
  await fireEvent.changeText(input, 'alien');
  await fireEvent(input, 'submitEditing', { nativeEvent: {} });
  const found = { id: 21, title: 'Found movie', releaseDate: '1979-05-25', overview: null, posterImageUrl: null };
  await act(() => repository.calls.at(-1)!.resolve({ ...page, items: [found], newerCursor: 'search-future' }));
  const calls = repository.calls.length;
  // The list reports the scroll it was commanded to make.
  await scrollTo(0);
  await act(() => new Promise(resolve => setTimeout(resolve, 200)));
  expect(repository.calls.slice(calls).map(call => call.query)).toEqual([]);
});

test('rows open the modal on press but keep the default cursor, not a pointing hand', async () => {
  const { repository } = await renderTimeline();
  await act(() => repository.calls[0].resolve({ ...page, items: [movie] }));
  expect(StyleSheet.flatten(screen.getByRole('button', { name: 'A movie' }).props.style)).toMatchObject({ cursor: 'auto' });
});

test('pressing a row opens the modal for that movie and closing returns to the list', async () => {
  const { repository, details, sessions } = await renderTimeline();
  const other = { ...movie, id: 14, title: 'Another movie' };
  await act(() => repository.calls[0].resolve({ ...page, items: [movie, other] }));
  expect(screen.queryByTestId('movie-details')).toBeNull();
  await fireEvent.press(screen.getByRole('button', { name: 'Another movie' }));
  expect(screen.getByTestId('movie-details').props['aria-label']).toBe('Another movie');
  expect(details.calls.map(call => call.id)).toEqual([14]);
  await fireEvent.press(screen.getByLabelText('Close movie details', { includeHiddenElements: true }));
  expect(screen.queryByTestId('movie-details')).toBeNull();
  expect(details.calls[0].signal.aborted).toBe(true);
  expect(screen.getByRole('button', { name: 'A movie' })).toBeTruthy();
  // A guest change closes an open modal.
  await fireEvent.press(screen.getByRole('button', { name: 'A movie' }));
  expect(screen.getByTestId('movie-details')).toBeTruthy();
  await act(() => sessions.createGuest());
  expect(screen.queryByTestId('movie-details')).toBeNull();
  // Let the search field's mount animation finish before the environment is torn down.
  await act(() => new Promise(resolve => setTimeout(resolve, 200)));
});

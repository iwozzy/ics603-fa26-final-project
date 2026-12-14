import { act, fireEvent, render, screen } from '@testing-library/react-native';
import { Dimensions, StyleSheet } from 'react-native';
import { MovieRow } from './MovieRow';
import { light } from './theme';
import { fonts, type } from './typography';

const movie = { id: 11, title: 'Bullet Train', releaseDate: '2022-08-03', overview: 'On the train.', posterImageUrl: null };

test('shows public movie text and reserves a decorative poster slot on image failure', async () => {
  const view = await render(<MovieRow movie={movie} />);
  expect(screen.getByRole('header', { name: 'Bullet Train' })).toBeTruthy();
  expect(screen.getByText('August, 2022')).toBeTruthy();
  expect(screen.getByText('On the train.')).toBeTruthy();
  expect(screen.getByTestId('poster-slot', { includeHiddenElements: true })).toHaveStyle({ width: 112, height: 160 });
  await view.rerender(<MovieRow movie={{ ...movie, overview: null, posterImageUrl: 'https://example.invalid/image.jpg' }} />);
  expect(screen.queryByText('On the train.')).toBeNull();
  await fireEvent(screen.container.queryAll(node => node.type === 'Image')[0], 'error');
  expect(screen.container.queryAll(node => node.type === 'Image')).toHaveLength(0);
  expect(screen.getByTestId('poster-slot', { includeHiddenElements: true })).toHaveStyle({ width: 112, height: 160 });
});

test('passes the rendered poster element to posterRef', async () => {
  const posterRef = jest.fn();
  await render(<MovieRow movie={{ ...movie, posterImageUrl: 'https://example.invalid/image.jpg' }} posterRef={posterRef} />);
  const image = screen.container.queryAll(node => node.type === 'Image')[0];
  expect(posterRef).toHaveBeenCalled();
  expect(posterRef.mock.calls.at(-1)?.[0]).toBeTruthy();
  await fireEvent(image, 'error');
  // A failed poster leaves nothing to sample.
  expect(posterRef.mock.calls.at(-1)?.[0]).toBeNull();
});

const flat = (node: { props: { style?: unknown } }) => StyleSheet.flatten(node.props.style as never);

test.each([[375, type.timelineTitleNarrow], [1024, type.timelineTitle]])('at %i px the title is the serif at the matching size', async (width, size) => {
  const window = Dimensions.get('window');
  const screenSize = Dimensions.get('screen');
  try {
    await act(() => Dimensions.set({ window: { ...window, width }, screen: { ...screenSize, width } }));
    await render(<MovieRow movie={movie} />);
    expect(flat(screen.getByRole('header', { name: 'Bullet Train' }))).toMatchObject({ ...size, fontFamily: fonts.serif, color: light.text });
  } finally {
    await act(() => Dimensions.set({ window, screen: screenSize }));
  }
});

test('a timeline row is airy, with a divider, a small poster radius and Inter meta', async () => {
  await render(<MovieRow movie={movie} />);
  const slot = screen.getByTestId('poster-slot', { includeHiddenElements: true });
  expect(flat(slot)).toMatchObject({ borderRadius: 2 });
  expect(flat(slot.parent!)).toMatchObject({ paddingVertical: 26, gap: 28, borderBottomWidth: 1, borderBottomColor: light.divider });
  expect(flat(screen.getByText('August, 2022'))).toMatchObject({ ...type.timelineDate, color: light.muted });
  expect(flat(screen.getByText('On the train.'))).toMatchObject({ ...type.timelineOverview, color: light.body });
});

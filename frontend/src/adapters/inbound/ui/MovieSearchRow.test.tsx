import { fireEvent, render, screen } from '@testing-library/react-native';
import { StyleSheet, Text } from 'react-native';
import { light } from './theme';
import { fonts, type } from './typography';
import { movieResult } from '../../../test-utils/fakes/movie-search';
import { MovieSearchRow } from './MovieSearchRow';

test.each([['2013-02-03', 'First line\n second  line', '2013 · First line second line'], [null, ' Overview ', 'Overview'], ['2013-02-03', null, '2013'], [null, null, null]] as const)('movie secondary metadata %s %s', async (releaseDate, overview, expected) => {
  const movie = { ...movieResult('Long distinguishing title').movies[0], releaseDate, overview };
  await render(<MovieSearchRow movie={movie} />);
  expect(screen.getByText(movie.title).props.numberOfLines).toBeUndefined();
  if (expected) {
    const text = screen.getByText(expected);
    expect(text.props.numberOfLines).toBe(1);
    expect(text.props.ellipsizeMode).toBe('tail');
  } else expect(screen.queryByTestId('movie-search-metadata')).toBeNull();
  expect(movie.overview).toBe(overview);
  expect(screen.getByTestId('movie-search-poster-placeholder', { includeHiddenElements: true })).toHaveStyle({ width: 46, height: 69 });
});
test('broken decorative poster uses reserved neutral placeholder', async () => {
  await render(<MovieSearchRow movie={{ ...movieResult('Title').movies[0], posterImageUrl: 'https://image.test/a.jpg' }} />);
  const poster = screen.getByTestId('movie-search-poster', { includeHiddenElements: true });
  expect(poster.props.accessible).toBe(false);
  await fireEvent(poster, 'error');
  expect(screen.getByTestId('movie-search-poster-placeholder', { includeHiddenElements: true })).toBeTruthy();
  expect(screen.getByText('Title')).toBeTruthy();
});

test('action group overlays the details', async () => {
  const movie = movieResult('Title').movies[0];
  const group = <Text testID="group">Add +</Text>;
  const view = await render(<MovieSearchRow movie={movie} actionGroup={group} />);
  const backdrop = screen.getByTestId('action-backdrop');
  expect(backdrop).toHaveStyle({ position: 'absolute', right: 0, opacity: 0, pointerEvents: 'none' });
  // The group sits in the absolutely positioned backdrop, out of the row's flex flow.
  const ancestors = [];
  for (let node = screen.getByTestId('group').parent; node; node = node.parent) ancestors.push(node);
  expect(ancestors).toContain(backdrop);
  await view.rerender(<MovieSearchRow movie={movie} actionGroup={group} actionsRevealed />);
  expect(screen.getByTestId('action-backdrop')).toHaveStyle({ opacity: 1, pointerEvents: 'box-none' });
});

test('a row without actions has no backdrop', async () => {
  await render(<MovieSearchRow movie={movieResult('Title').movies[0]} />);
  expect(screen.queryByTestId('action-backdrop')).toBeNull();
});

test('a search row has a serif title, Inter meta, a divider and a 2px poster radius', async () => {
  await render(<MovieSearchRow movie={movieResult('Title').movies[0]} />);
  const title = screen.getByText('Title');
  expect(StyleSheet.flatten(title.props.style)).toMatchObject({ ...type.rowTitle, color: light.text });
  expect(StyleSheet.flatten(screen.getByTestId('movie-search-metadata').props.style)).toMatchObject({ ...type.rowMeta, color: light.muted });
  expect(screen.getByTestId('movie-search-poster-placeholder', { includeHiddenElements: true })).toHaveStyle({ borderRadius: 2 });
  let row = title.parent;
  while (row && StyleSheet.flatten(row.props.style)?.flexDirection !== 'row') row = row.parent;
  expect(StyleSheet.flatten(row!.props.style)).toMatchObject({ borderBottomWidth: 1, borderBottomColor: light.divider });
});

test('a very long serif title still leaves the actions overlaid, not pushed below', async () => {
  const movie = movieResult('A'.repeat(200)).movies[0];
  await render(<MovieSearchRow movie={movie} actionGroup={<Text testID="group">Add +</Text>} actionsRevealed />);
  expect(screen.getByTestId('action-backdrop')).toHaveStyle({ position: 'absolute', right: 0 });
  expect(StyleSheet.flatten(screen.getByText(movie.title).props.style).fontFamily).toBe(fonts.serif);
});

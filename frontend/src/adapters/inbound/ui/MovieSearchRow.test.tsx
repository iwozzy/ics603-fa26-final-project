import { fireEvent, render, screen } from '@testing-library/react-native';
import { extractedTitle, movieResult } from '../../../test-utils/fakes/movie-search';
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
test('extracted title row shows placeholder and title only', async () => {
  await render(<MovieSearchRow movie={extractedTitle('The Truman Show')} />);
  expect(screen.getByText('The Truman Show')).toBeTruthy();
  expect(screen.getByTestId('movie-search-poster-placeholder', { includeHiddenElements: true })).toHaveStyle({ width: 46, height: 69 });
  expect(screen.queryByTestId('movie-search-poster', { includeHiddenElements: true })).toBeNull();
  expect(screen.queryByTestId('movie-search-metadata')).toBeNull();
});

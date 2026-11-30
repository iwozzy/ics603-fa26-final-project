import { render, screen, within } from '@testing-library/react-native';
import { movieResult } from '../../../test-utils/fakes/movie-search';
import { MovieSearchResults } from './MovieSearchResults';
test('test_duplicate_movie_ids_have_separate_rows', async () => {
  const movies = Array.from({ length: 7 }, (_, i) => movieResult('Title ' + i).movies[0]);
  await render(<MovieSearchResults movies={movies} resultSetKey="query" />);
  for (let i = 0; i < 7; i++) expect(within(screen.getByTestId('movie-search-result-' + i)).getByText('Title ' + i)).toBeTruthy();
});

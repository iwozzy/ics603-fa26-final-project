import { SearchMovies } from './search-movies';
test('test_movie_use_case_validates_before_delegating', async () => {
  const search = jest.fn(async (query: string) => ({ query, movies: [] }));
  const useCase = new SearchMovies({ search });
  const signal = new AbortController().signal;
  await expect(useCase.execute('  ', signal)).rejects.toThrow();
  expect(search).not.toHaveBeenCalled();
  await expect(useCase.execute(' Title  two ', signal)).resolves.toEqual({ query: 'Title  two', movies: [] });
  expect(search).toHaveBeenCalledWith('Title  two', signal);
});

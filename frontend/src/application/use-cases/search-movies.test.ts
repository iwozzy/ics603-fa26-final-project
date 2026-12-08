import { SearchMovies } from './search-movies';
import { InvalidQuery } from '../../domain/errors';
import { MAX_PHOTO_BYTES } from '../../domain/movie-photo';
test('test_movie_use_case_validates_before_delegating', async () => {
  const search = jest.fn(async (query: string) => ({ query, movies: [] }));
  const useCase = new SearchMovies({ search, searchPhoto: jest.fn() });
  const signal = new AbortController().signal;
  await expect(useCase.execute('  ', signal)).rejects.toThrow();
  expect(search).not.toHaveBeenCalled();
  await expect(useCase.execute(' Title  two ', signal)).resolves.toEqual({ query: 'Title  two', movies: [] });
  expect(search).toHaveBeenCalledWith('Title  two', signal);
});

test('movie use case accepts pasted notes up to 2000 code points', async () => {
  const search = jest.fn(async (query: string) => ({ query, movies: [] }));
  const useCase = new SearchMovies({ search, searchPhoto: jest.fn() });
  const signal = new AbortController().signal;
  const note = 'é'.repeat(2000);
  await expect(useCase.execute(` ${note} `, signal)).resolves.toEqual({ query: note, movies: [] });
  await expect(useCase.execute('é'.repeat(2001), signal)).rejects.toThrow();
  expect(search).toHaveBeenCalledTimes(1);
});

test('photo search rejects empty and oversized images without a request', async () => {
  const searchPhoto = jest.fn(async () => ({ movies: [] }));
  const useCase = new SearchMovies({ search: jest.fn(), searchPhoto });
  const signal = new AbortController().signal;
  await expect(useCase.executePhoto(new Blob([]), signal)).rejects.toThrow(InvalidQuery);
  await expect(useCase.executePhoto(new Blob([new Uint8Array(MAX_PHOTO_BYTES + 1)]), signal)).rejects.toThrow(InvalidQuery);
  expect(searchPhoto).not.toHaveBeenCalled();
  const atCap = new Blob([new Uint8Array(MAX_PHOTO_BYTES)]);
  await expect(useCase.executePhoto(atCap, signal)).resolves.toEqual({ movies: [] });
  expect(searchPhoto).toHaveBeenCalledWith(atCap, signal);
});

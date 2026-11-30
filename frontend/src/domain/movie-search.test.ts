import { normalizeQuery } from './search';
test('test_movie_query_codepoint_bounds', () => {
  expect(normalizeQuery(' ' + '😀'.repeat(200) + ' ')).toBe('😀'.repeat(200));
  expect(normalizeQuery(" Timothée  O'Neil & 李😀 ")).toBe("Timothée  O'Neil & 李😀");
  for (const raw of ['', '  ', '😀'.repeat(201)]) expect(() => normalizeQuery(raw)).toThrow();
});

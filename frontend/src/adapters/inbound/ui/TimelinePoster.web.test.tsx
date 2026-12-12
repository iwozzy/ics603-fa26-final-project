import { render } from '@testing-library/react-native';
import { TimelinePoster } from './TimelinePoster.web';

const URI = 'https://image.tmdb.org/t/p/w500/poster.jpg';
const img = async (uri: string) => {
  const view = await render(<TimelinePoster uri={uri} onError={() => {}} posterRef={() => {}} />);
  const json = view.toJSON();
  if (json === null || Array.isArray(json)) throw new Error('expected one element');
  return json;
};

it('loads the poster in CORS mode', async () => {
  const poster = await img(URI);
  expect(poster.type).toBe('img');
  expect(poster.props.crossOrigin).toBe('anonymous');
});

// TMDB's CDN sends Access-Control-Allow-Origin only to requests carrying an Origin, with no
// Vary: Origin, cached for a year. A copy of the same URL cached by a non-CORS load would
// fail this CORS load, so the CORS request gets its own URL (the CDN ignores the query).
it('requests its own cache entry, never a copy cached by a non-CORS load of the same URL', async () => {
  expect((await img(URI)).props.src).toBe(URI + '?cors');
  expect((await img(URI + '?v=2')).props.src).toBe(URI + '?v=2&cors');
});

import { pickStripColors } from './strip-colors';

it('starts with the most vivid colour', () =>
  expect(pickStripColors(['#808080', '#cc3333', '#ff0000', '#776655'])[0]).toBe('#ff0000'));

it('picks the three most vivid colours that differ clearly, skipping a near-duplicate', () =>
  // #f80808 is more vivid than #00aa00 but barely differs from #ff0000.
  expect(pickStripColors(['#ff0000', '#f80808', '#0000ff', '#888888', '#00aa00'])).toEqual(['#0000ff', '#ff0000', '#00aa00']));

it('still picks three when every colour is similar, taking the most different ones', () => {
  const picked = pickStripColors(['#ff0000', '#f80808', '#f01010', '#e81818']);
  expect(picked).toHaveLength(3);
  expect(picked[0]).toBe('#ff0000');
  expect(picked).toContain('#e81818');
});

it('returns every colour, most vivid first, when there are fewer than three', () => {
  expect(pickStripColors(['#ff0000', '#0000ff'])).toEqual(['#0000ff', '#ff0000']);
  expect(pickStripColors([])).toEqual([]);
});

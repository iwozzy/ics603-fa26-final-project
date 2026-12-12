import { pickStripColors } from './strip-colors';

it('starts with the most vivid colour', () =>
  expect(pickStripColors(['#808080', '#cc3333', '#ff0000', '#776655'])[0]).toBe('#ff0000'));

it('then picks the colour most different from those already picked, not the most vivid one', () =>
  // After blue, red is more vivid, but yellow is farther from blue.
  expect(pickStripColors(['#0000ff', '#ff0000', '#ffee00', '#00aa88'])).toEqual(['#0000ff', '#ffee00', '#ff0000']));

it('passes over colours below the vividness floor, even the most different one', () =>
  // Cream (#e8e0c8) is the farthest from blue but barely tinted.
  expect(pickStripColors(['#0000ff', '#e8e0c8', '#ff0000', '#00aa88'])).toEqual(['#0000ff', '#ff0000', '#00aa88']));

it('falls back to the most different colours when none left is vivid enough', () =>
  expect(pickStripColors(['#0000ff', '#c8b89a', '#e8e0c8'])).toEqual(['#0000ff', '#e8e0c8', '#c8b89a']));

it('returns every colour, most vivid first, when there are fewer than three', () => {
  expect(pickStripColors(['#ff0000', '#0000ff'])).toEqual(['#0000ff', '#ff0000']);
  expect(pickStripColors([])).toEqual([]);
});

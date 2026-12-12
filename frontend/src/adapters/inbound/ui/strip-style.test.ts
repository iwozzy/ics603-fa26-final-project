import { pickPosterColors, posterGradient, stripShares, type PosterColor } from './strip-style';

const c = (hex: string, area: number, lightness = 0.5): PosterColor => ({ hex, area, lightness });
const hexes = (colors: readonly PosterColor[]) => colors.map(color => color.hex);

describe('pickPosterColors', () => {
  it('keeps all of three or fewer colours, whatever their area or lightness, largest area first', () =>
    expect(hexes(pickPosterColors([c('#aa0000', 0.001, 0.05), c('#00bb00', 0.5), c('#0000cc', 0.2)]))).toEqual(['#00bb00', '#0000cc', '#aa0000']));

  it('drops colours under 1% area, then dark colours among the top two by area', () =>
    expect(hexes(pickPosterColors([
      c('#111111', 0.5, 0.1), // largest, dark: dropped
      c('#bbbbbb', 0.2, 0.5), // second
      c('#222222', 0.15, 0.1), // dark but third: kept
      c('#dddddd', 0.1, 0.6),
      c('#eeeeee', 0.005, 0.9), // under 1%: dropped
    ]))).toEqual(['#bbbbbb', '#222222', '#dddddd']));

  it('drops only one dark colour from the top two: the larger', () =>
    expect(hexes(pickPosterColors([c('#111111', 0.4, 0.1), c('#222222', 0.3, 0.2), c('#bbbbbb', 0.2), c('#dddddd', 0.1)])))
      .toEqual(['#222222', '#bbbbbb', '#dddddd']));

  it('keeps a colour at exactly 1% area and 26 lightness', () =>
    expect(hexes(pickPosterColors([c('#111111', 0.5, 0.26), c('#222222', 0.3), c('#333333', 0.1), c('#444444', 0.01)])))
      .toEqual(['#111111', '#222222', '#333333', '#444444']));

  it('keeps at most the four largest', () =>
    expect(hexes(pickPosterColors(['#1', '#2', '#3', '#4', '#5', '#6', '#7'].map((hex, i) => c(hex, 0.3 - i * 0.03)))))
      .toEqual(['#1', '#2', '#3', '#4']));

  it('can leave no colours', () =>
    expect(pickPosterColors([c('#1', 0.009), c('#2', 0.008), c('#3', 0.007), c('#4', 0.006)])).toEqual([]));
});

describe('stripShares', () => {
  it('splits equal areas equally', () => expect(stripShares([0.3, 0.3, 0.3])).toEqual([1 / 3, 1 / 3, 1 / 3]));

  it('gives a larger area more of the strip, but less than in proportion', () => {
    const [big, small] = stripShares([0.8, 0.2]);
    expect(big + small).toBeCloseTo(1);
    expect(big).toBeGreaterThan(0.5);
    expect(big).toBeLessThan(0.8);
  });

  it('keeps every colour at least 1/n² of the strip', () => {
    const shares = stripShares([0.96, 0.01, 0.01, 0.01, 0.01]);
    [0.84, 0.04, 0.04, 0.04, 0.04].forEach((share, i) => expect(shares[i]).toBeCloseTo(share));
  });
});

describe('posterGradient', () => {
  it('centres each colour in its share of the strip', () =>
    expect(posterGradient([{ hex: '#111111', area: 0.4 }, { hex: '#222222', area: 0.4 }])).toBe('linear-gradient(90deg, #111111 25%, #222222 75%)'));

  it('places weighted stops from the shares', () => {
    const [first] = stripShares([0.8, 0.2]);
    const at = (share: number) => +(share * 100).toFixed(2);
    expect(posterGradient([{ hex: '#111111', area: 0.8 }, { hex: '#222222', area: 0.2 }]))
      .toBe(`linear-gradient(90deg, #111111 ${at(first / 2)}%, #222222 ${at(first + (1 - first) / 2)}%)`);
  });

  it('draws a single colour flat, and nothing for no colours', () => {
    expect(posterGradient([{ hex: '#111111', area: 0.9 }])).toBe('linear-gradient(90deg, #111111, #111111)');
    expect(posterGradient([])).toBeNull();
  });
});

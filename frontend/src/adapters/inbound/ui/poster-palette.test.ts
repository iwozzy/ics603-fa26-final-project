// The lint resolver maps both paths to the .web file; they are the native and web modules.
// eslint-disable-next-line import/no-duplicates
import { posterGradient as nativeGradient, samplePosterPalette as sampleNative } from './poster-palette';
// eslint-disable-next-line import/no-duplicates
import { posterGradient, samplePosterPalette } from './poster-palette.web';
import { pickStripColors } from './strip-colors';

const mockGetPaletteSync = jest.fn();
jest.mock('colorthief', () => ({ getPaletteSync: (...args: unknown[]) => mockGetPaletteSync(...args) }));

class FakeImage { complete = true; naturalWidth = 100; }
const image = (fields: Partial<FakeImage> = {}) => Object.assign(new FakeImage(), fields);
const color = (hex: string) => ({ hex: () => hex });
const globals = globalThis as { HTMLImageElement?: unknown };
let original: unknown;
beforeAll(() => { original = globals.HTMLImageElement; globals.HTMLImageElement = FakeImage; });
afterAll(() => { globals.HTMLImageElement = original; });
beforeEach(() => { mockGetPaletteSync.mockReset(); });

it('pads a short palette to three stops', () =>
  expect(posterGradient(['#111111', '#222222'])).toBe('linear-gradient(90deg, #111111, #222222, #222222)'));

it('uses exactly three stops in palette order', () =>
  expect(posterGradient(['#1', '#2', '#3', '#4', '#5'])).toBe('linear-gradient(90deg, #1, #2, #3)'));

it('returns null for no colours', () => expect(posterGradient([])).toBeNull());

it('returns null for an image that has not loaded', () => {
  expect(samplePosterPalette(image({ complete: false }))).toBeNull();
  expect(samplePosterPalette(image({ naturalWidth: 0 }))).toBeNull();
  expect(mockGetPaletteSync).not.toHaveBeenCalled();
});

it('returns null for anything that is not an image element', () => {
  for (const element of [null, undefined, {}, { complete: true, naturalWidth: 10 }]) expect(samplePosterPalette(element)).toBeNull();
  expect(mockGetPaletteSync).not.toHaveBeenCalled();
});

it('returns null when sampling throws (tainted canvas)', () => {
  mockGetPaletteSync.mockImplementation(() => { throw new Error('SecurityError'); });
  expect(samplePosterPalette(image())).toBeNull();
});

it('returns null when Color Thief finds no palette', () => {
  mockGetPaletteSync.mockReturnValue(null);
  expect(samplePosterPalette(image())).toBeNull();
});

it('samples nine colours from Color Thief and keeps the three it picks', () => {
  const element = image();
  const nine = ['#aa0000', '#00bb00', '#0000cc', '#b00505', '#777777', '#cc9900', '#003300', '#ffeeee', '#5500aa'];
  mockGetPaletteSync.mockReturnValue(nine.map(color));
  const picked = samplePosterPalette(element);
  expect(picked).toEqual(pickStripColors(nine));
  expect(picked).toHaveLength(3);
  // Grey, black and washed-out pixels are left out, so the strip isn't muddy.
  expect(mockGetPaletteSync).toHaveBeenCalledWith(element, { colorCount: 9, minSaturation: 0.15, ignoreWhite: false });
});

it('native sampling is always null', () => {
  expect(sampleNative(image())).toBeNull();
  expect(nativeGradient).toBe(posterGradient);
});

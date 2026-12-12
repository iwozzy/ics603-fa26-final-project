// The lint resolver maps both paths to the .web file; they are the native and web modules.
// eslint-disable-next-line import/no-duplicates
import { posterGradient as nativeGradient, samplePosterPalette as sampleNative } from './poster-palette';
// eslint-disable-next-line import/no-duplicates
import { posterGradient, samplePosterPalette } from './poster-palette.web';
import { pickPosterColors } from './strip-style';

const mockExtract = jest.fn();
jest.mock('extract-colors', () => ({ extractColorsFromImageData: (...args: unknown[]) => mockExtract(...args) }));

class FakeImage { complete = true; naturalWidth = 500; naturalHeight = 750; width = 112; height = 160; }
const image = (fields: Partial<FakeImage> = {}) => Object.assign(new FakeImage(), fields);
const color = (hex: string, area: number) => ({ hex, area, lightness: 0.5, red: 0, green: 0, blue: 0, hue: 0, saturation: 0, intensity: 0 });

const pixels = { data: new Uint8ClampedArray(4), width: 500, height: 750 };
const context = { drawImage: jest.fn(), getImageData: jest.fn() };
const canvas = { width: 0, height: 0, getContext: jest.fn() };
const globals = globalThis as { HTMLImageElement?: unknown; document?: unknown };
let originals: [unknown, unknown];
beforeAll(() => {
  originals = [globals.HTMLImageElement, globals.document];
  globals.HTMLImageElement = FakeImage;
  globals.document = { createElement: (tag: string) => tag === 'canvas' ? canvas : null };
});
afterAll(() => { [globals.HTMLImageElement, globals.document] = originals; });
beforeEach(() => {
  mockExtract.mockReset();
  context.drawImage.mockReset();
  context.getImageData.mockReset().mockReturnValue(pixels);
  canvas.getContext.mockReset().mockReturnValue(context);
});

it('passes the whole poster, at its natural size, to extract-colors with distance 0.17 and lightness distance 0.35', () => {
  const element = image();
  mockExtract.mockReturnValue([color('#aa0000', 0.5), color('#00bb00', 0.3)]);
  expect(samplePosterPalette(element)).toEqual([{ hex: '#aa0000', area: 0.5 }, { hex: '#00bb00', area: 0.3 }]);
  // The displayed size (width/height) would crop the poster: draw its natural size.
  expect([canvas.width, canvas.height]).toEqual([500, 750]);
  expect(context.drawImage).toHaveBeenCalledWith(element, 0, 0);
  expect(context.getImageData).toHaveBeenCalledWith(0, 0, 500, 750);
  expect(mockExtract).toHaveBeenCalledWith(pixels, { distance: 0.17, lightnessDistance: 0.35 });
});

it('keeps the colours pickPosterColors picks, with their areas', () => {
  const extracted = [color('#111111', 0.4), color('#aa0000', 0.3), color('#00bb00', 0.2), color('#0000cc', 0.005)];
  mockExtract.mockReturnValue(extracted);
  expect(samplePosterPalette(image())).toEqual(pickPosterColors(extracted.map(({ hex, area }) => ({ hex, area }))));
  expect(samplePosterPalette(image())).toEqual([{ hex: '#111111', area: 0.4 }, { hex: '#aa0000', area: 0.3 }, { hex: '#00bb00', area: 0.2 }]);
});

it('returns null when no colour is left', () => {
  mockExtract.mockReturnValue([color('#1', 0.009), color('#2', 0.008), color('#3', 0.007), color('#4', 0.006)]);
  expect(samplePosterPalette(image())).toBeNull();
  mockExtract.mockReturnValue([]);
  expect(samplePosterPalette(image())).toBeNull();
});

it('returns null for an image that has not loaded', () => {
  expect(samplePosterPalette(image({ complete: false }))).toBeNull();
  expect(samplePosterPalette(image({ naturalWidth: 0 }))).toBeNull();
  expect(mockExtract).not.toHaveBeenCalled();
});

it('returns null for anything that is not an image element', () => {
  for (const element of [null, undefined, {}, { complete: true, naturalWidth: 10 }]) expect(samplePosterPalette(element)).toBeNull();
  expect(mockExtract).not.toHaveBeenCalled();
});

it('returns null when the pixels cannot be read (tainted canvas)', () => {
  context.getImageData.mockImplementation(() => { throw new Error('SecurityError'); });
  expect(samplePosterPalette(image())).toBeNull();
  canvas.getContext.mockReturnValue(null);
  expect(samplePosterPalette(image())).toBeNull();
  expect(mockExtract).not.toHaveBeenCalled();
});

it('native sampling is always null', () => {
  expect(sampleNative(image())).toBeNull();
  expect(nativeGradient).toBe(posterGradient);
});

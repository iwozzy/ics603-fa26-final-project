import { getPaletteSync } from 'colorthief';

import { pickStripColors } from './strip-colors';

export { posterGradient } from './strip-style';

// Colours sampled from the poster; the strip keeps the three that pickStripColors chooses.
const SAMPLE_SIZE = 9;
// Pixels below this HSV saturation (grey, black, washed out) are left out of the palette.
// Light but tinted pixels count: Color Thief's own near-white filter is off (ignoreWhite: false).
const MIN_SATURATION = 0.15;

/**
 * Samples the poster the timeline row already loaded; nothing is fetched again.
 * Any element that is not a loaded image, and any sampling error (a canvas
 * tainted by a non-CORS image, for one), gives null and the neutral strip.
 */
export function samplePosterPalette(element: unknown): readonly string[] | null {
  if (typeof HTMLImageElement === 'undefined' || !(element instanceof HTMLImageElement)) return null;
  if (!element.complete || element.naturalWidth <= 0) return null;
  try {
    const palette = getPaletteSync(element, { colorCount: SAMPLE_SIZE, minSaturation: MIN_SATURATION, ignoreWhite: false });
    return palette ? pickStripColors(palette.map(color => color.hex())) : null;
  } catch {
    return null;
  }
}

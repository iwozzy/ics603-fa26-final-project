import { getPaletteSync } from 'colorthief';

import { PALETTE_SIZE } from './strip-style';

export { posterGradient } from './strip-style';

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
    return getPaletteSync(element, { colorCount: PALETTE_SIZE, minSaturation: MIN_SATURATION, ignoreWhite: false })?.map(color => color.hex()) ?? null;
  } catch {
    return null;
  }
}

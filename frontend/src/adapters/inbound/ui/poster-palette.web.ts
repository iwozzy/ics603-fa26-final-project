import { getPaletteSync } from 'colorthief';

export { posterGradient } from './poster-palette';

/**
 * Samples the poster the timeline row already loaded; nothing is fetched again.
 * Any element that is not a loaded image, and any sampling error (a canvas
 * tainted by a non-CORS image, for one), gives null and the neutral strip.
 */
export function samplePosterPalette(element: unknown): readonly string[] | null {
  if (typeof HTMLImageElement === 'undefined' || !(element instanceof HTMLImageElement)) return null;
  if (!element.complete || element.naturalWidth <= 0) return null;
  try {
    return getPaletteSync(element, { colorCount: 5 })?.map(color => color.hex()) ?? null;
  } catch {
    return null;
  }
}

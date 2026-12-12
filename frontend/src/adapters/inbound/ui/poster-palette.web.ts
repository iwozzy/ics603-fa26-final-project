import { extractColorsFromImageData } from 'extract-colors';

import { pickPosterColors, type StripColor } from './strip-style';

export { posterGradient } from './strip-style';

// extract-colors options: merge colours closer than 0.17 (0 to 1, black to white; default 0.22),
// and same-palette colours whose lightness differs by under 0.35 (default 0.2).
const OPTIONS = { distance: 0.17, lightnessDistance: 0.35 } as const;

/**
 * Colours of the poster the timeline row already loaded, by extract-colors with `OPTIONS`,
 * as `pickPosterColors` keeps them; nothing is fetched again. The poster is drawn at its natural size: the
 * library's own element path draws an <img> at its displayed size, which crops it.
 * Any element that is not a loaded image, and any error reading its pixels (a canvas
 * tainted by a non-CORS image, for one), gives null and the neutral strip.
 */
export function samplePosterPalette(element: unknown): readonly StripColor[] | null {
  if (typeof HTMLImageElement === 'undefined' || !(element instanceof HTMLImageElement)) return null;
  if (!element.complete || element.naturalWidth <= 0) return null;
  try {
    const { naturalWidth: width, naturalHeight: height } = element;
    const canvas = document.createElement('canvas');
    canvas.width = width;
    canvas.height = height;
    const context = canvas.getContext('2d');
    if (!context) return null;
    context.drawImage(element, 0, 0);
    const extracted = extractColorsFromImageData(context.getImageData(0, 0, width, height), OPTIONS);
    const colors = pickPosterColors(extracted.map(({ hex, area }) => ({ hex, area })));
    return colors.length ? colors : null;
  } catch {
    return null;
  }
}

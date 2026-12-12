import { extractColorsFromImageData } from 'extract-colors';

export { posterGradient } from './strip-style';

// Colours covering less of the poster than this are left out of the strip.
const MIN_AREA = 0.002;
// extract-colors merges colours closer than this (0 to 1, black to white); its default is 0.22.
const DISTANCE = 0.17;

/**
 * Colours of the poster the timeline row already loaded, by extract-colors with its defaults
 * apart from `DISTANCE`, in its order; nothing is fetched again. The poster is drawn at its natural size: the
 * library's own element path draws an <img> at its displayed size, which crops it.
 * Any element that is not a loaded image, and any error reading its pixels (a canvas
 * tainted by a non-CORS image, for one), gives null and the neutral strip.
 */
export function samplePosterPalette(element: unknown): readonly string[] | null {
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
    const colors = extractColorsFromImageData(context.getImageData(0, 0, width, height), { distance: DISTANCE })
      .filter(color => color.area >= MIN_AREA)
      .map(color => color.hex);
    return colors.length ? colors : null;
  } catch {
    return null;
  }
}

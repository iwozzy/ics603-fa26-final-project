import type { StripColor } from './strip-style';

export { posterGradient } from './strip-style';

/** Native shows the neutral strip: there is no loaded poster element to sample. */
export function samplePosterPalette(_element: unknown): readonly StripColor[] | null {
  return null;
}

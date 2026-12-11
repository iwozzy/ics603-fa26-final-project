export { posterGradient } from './strip-style';

/** Native shows the neutral strip: there is no loaded poster element to sample. */
export function samplePosterPalette(_element: unknown): readonly string[] | null {
  return null;
}

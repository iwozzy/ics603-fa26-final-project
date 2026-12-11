/** Five stops of `linear-gradient(90deg, …)` in palette order; a short palette repeats its last colour. */
export function posterGradient(colors: readonly string[]): string | null {
  if (!colors.length) return null;
  const stops = Array.from({ length: 5 }, (_, i) => colors[Math.min(i, colors.length - 1)]);
  return `linear-gradient(90deg, ${stops.join(', ')})`;
}

/** Native shows the neutral strip: there is no loaded poster element to sample. */
export function samplePosterPalette(_element: unknown): readonly string[] | null {
  return null;
}

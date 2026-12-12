// The movie details strip's platform-free values. Both platform files of
// ThemedStrip and poster-palette import from here: on web, `./ThemedStrip`
// and `./poster-palette` resolve to the .web files themselves, so a .web file
// re-exporting from its own base name would loop.

export const STRIP_HEIGHT = 48;

/** Colours sampled from the poster, and stops in the strip's gradient. */
export const PALETTE_SIZE = 3;

/** `PALETTE_SIZE` stops of `linear-gradient(90deg, …)` in palette order; a short palette repeats its last colour. */
export function posterGradient(colors: readonly string[]): string | null {
  if (!colors.length) return null;
  const stops = Array.from({ length: PALETTE_SIZE }, (_, i) => colors[Math.min(i, colors.length - 1)]);
  return `linear-gradient(90deg, ${stops.join(', ')})`;
}

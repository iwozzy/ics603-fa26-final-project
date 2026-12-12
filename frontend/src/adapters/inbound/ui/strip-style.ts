// The movie details strip's platform-free values. Both platform files of
// ThemedStrip and poster-palette import from here: on web, `./ThemedStrip`
// and `./poster-palette` resolve to the .web files themselves, so a .web file
// re-exporting from its own base name would loop.

export const STRIP_HEIGHT = 48;

/** One stop per colour, in order; a single colour is drawn flat. */
export function posterGradient(colors: readonly string[]): string | null {
  if (!colors.length) return null;
  const stops = colors.length === 1 ? [colors[0], colors[0]] : colors;
  return `linear-gradient(90deg, ${stops.join(', ')})`;
}

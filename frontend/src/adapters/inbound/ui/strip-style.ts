// The movie details strip's platform-free values. Both platform files of
// ThemedStrip and poster-palette import from here: on web, `./ThemedStrip`
// and `./poster-palette` resolve to the .web files themselves, so a .web file
// re-exporting from its own base name would loop.

export const STRIP_HEIGHT = 48;

/** A colour sampled from the poster: `area` is its share of the image, `lightness` its HSL lightness, both 0 to 1. */
export interface PosterColor { readonly hex: string; readonly area: number; readonly lightness: number }
/** A colour drawn in the strip, weighted by its area. */
export interface StripColor { readonly hex: string; readonly area: number }

const KEEP_ALL = 3; // this many colours or fewer are all kept
const MIN_AREA = 0.01;
const LEADERS = 2; // the largest colours, of which one dark colour is dropped
const MIN_LEADER_LIGHTNESS = 0.26;
const MAX_COLORS = 4;
// Area is raised to this power to weight the strip: larger colours get more, but less than in proportion.
const WEIGHT_EXPONENT = 0.7;

/**
 * Largest area first. Three or fewer colours are all kept. Otherwise colours under 1% area
 * go, then the larger of the two largest left if darker than 26% lightness (only one), and
 * at most the four largest stay.
 */
export function pickPosterColors(colors: readonly PosterColor[]): PosterColor[] {
  const byArea = [...colors].sort((x, y) => y.area - x.area);
  if (byArea.length <= KEEP_ALL) return byArea;
  const kept = byArea.filter(color => color.area >= MIN_AREA);
  const dark = kept.slice(0, LEADERS).findIndex(color => color.lightness < MIN_LEADER_LIGHTNESS);
  if (dark >= 0) kept.splice(dark, 1);
  return kept.slice(0, MAX_COLORS);
}

/**
 * Each colour's share of the strip: area^`WEIGHT_EXPONENT`, normalised, with no share
 * under 1/n² of the strip for n colours.
 */
export function stripShares(areas: readonly number[]): number[] {
  const floor = 1 / areas.length ** 2;
  const weights = areas.map(area => Math.max(area, 0) ** WEIGHT_EXPONENT);
  const shares = areas.map(() => 0);
  const floored = new Set<number>();
  for (;;) {
    const free = areas.map((_, i) => i).filter(i => !floored.has(i));
    const budget = 1 - floored.size * floor;
    const total = free.reduce((sum, i) => sum + weights[i], 0);
    for (const i of free) shares[i] = total > 0 ? budget * weights[i] / total : budget / free.length;
    const under = free.filter(i => shares[i] < floor);
    if (!under.length) return shares;
    for (const i of under) { floored.add(i); shares[i] = floor; }
  }
}

const percent = (fraction: number) => +(fraction * 100).toFixed(2);

/** Each colour's stop sits at the centre of its share of the strip; a single colour is drawn flat. */
export function posterGradient(colors: readonly StripColor[]): string | null {
  if (!colors.length) return null;
  if (colors.length === 1) return `linear-gradient(90deg, ${colors[0].hex}, ${colors[0].hex})`;
  const shares = stripShares(colors.map(color => color.area));
  let start = 0;
  const stops = colors.map((color, i) => {
    const centre = start + shares[i] / 2;
    start += shares[i];
    return `${color.hex} ${percent(centre)}%`;
  });
  return `linear-gradient(90deg, ${stops.join(', ')})`;
}

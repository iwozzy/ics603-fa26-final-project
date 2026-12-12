import { PALETTE_SIZE } from './strip-style';

type Lab = readonly [l: number, a: number, b: number];

// OKLCH chroma a colour needs to be picked after the first: keeps out near-greys and faint tints.
const MIN_CHROMA = 0.05;

function linear(channel: number): number {
  const c = channel / 255;
  return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
}

/** A `#rrggbb` colour in OKLab, a perceptual colour space. */
function oklab(hex: string): Lab {
  const n = parseInt(hex.slice(1, 7), 16);
  const [r, g, b] = [linear((n >> 16) & 255), linear((n >> 8) & 255), linear(n & 255)];
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  return [
    0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
    1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
    0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s,
  ];
}

/** OKLCH chroma: how vivid a colour looks. Dark and washed-out colours score low. */
const chroma = ([, a, b]: Lab) => Math.hypot(a, b);
const distance = (x: Lab, y: Lab) => Math.hypot(x[0] - y[0], x[1] - y[1], x[2] - y[2]);

/**
 * Up to `PALETTE_SIZE` colours for the strip, in the order picked: the most vivid colour,
 * then each time the one most different from those already picked among colours at least
 * `MIN_CHROMA` vivid. When none is that vivid, the most different of the rest.
 */
export function pickStripColors(colors: readonly string[]): string[] {
  const remaining = colors.map(hex => ({ hex, lab: oklab(hex) })).sort((x, y) => chroma(y.lab) - chroma(x.lab));
  const picked: typeof remaining = [];
  while (picked.length < PALETTE_SIZE && remaining.length) {
    const vivid = remaining.some(c => chroma(c.lab) >= MIN_CHROMA);
    // How far each candidate is from its nearest picked colour; the first pick has none, so all tie.
    const spread = remaining.map(c => vivid && chroma(c.lab) < MIN_CHROMA ? -1 : Math.min(...picked.map(p => distance(c.lab, p.lab))));
    // Ties keep the more vivid colour: remaining is sorted by chroma and indexOf finds the first.
    picked.push(...remaining.splice(spread.indexOf(Math.max(...spread)), 1));
  }
  return picked.map(c => c.hex);
}

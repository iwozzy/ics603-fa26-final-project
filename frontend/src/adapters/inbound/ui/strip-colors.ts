import { PALETTE_SIZE } from './strip-style';

type Lab = readonly [l: number, a: number, b: number];

// OKLab distance at which two colours read as clearly different.
const MIN_DIFFERENCE = 0.1;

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
 * then each time the most vivid one that differs clearly from those already picked. When
 * none does, the one most different from them.
 */
export function pickStripColors(colors: readonly string[]): string[] {
  const remaining = colors.map(hex => ({ hex, lab: oklab(hex) })).sort((x, y) => chroma(y.lab) - chroma(x.lab));
  const picked: typeof remaining = [];
  while (picked.length < PALETTE_SIZE && remaining.length) {
    const nearest = remaining.map(c => Math.min(...picked.map(p => distance(c.lab, p.lab))));
    let index = nearest.findIndex(d => d >= MIN_DIFFERENCE);
    if (index < 0) index = nearest.indexOf(Math.max(...nearest));
    picked.push(...remaining.splice(index, 1));
  }
  return picked.map(c => c.hex);
}

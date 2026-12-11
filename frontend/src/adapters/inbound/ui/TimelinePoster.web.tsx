import type { TimelinePosterProps } from './TimelinePoster';

const style = { position: 'absolute', top: 0, left: 0, width: '100%', height: '100%', objectFit: 'cover', display: 'block' } as const;

/**
 * TMDB's CDN sends `Access-Control-Allow-Origin: *` only to requests that carry an Origin,
 * without `Vary: Origin`, and lets browsers cache posters for a year. A copy of the same URL
 * cached by an earlier non-CORS load (as every poster was before timeline posters loaded in
 * CORS mode) lacks the header and would fail this load, so the CORS request uses its own URL.
 * The CDN ignores the query.
 */
function corsUrl(uri: string): string {
  return uri + (uri.includes('?') ? '&' : '?') + 'cors';
}

/**
 * A plain CORS-mode <img>: a canvas can read its pixels, so the movie details strip
 * samples this element instead of downloading the poster again.
 */
export function TimelinePoster({ uri, onError, posterRef }: TimelinePosterProps) {
  return <img ref={posterRef} src={corsUrl(uri)} crossOrigin="anonymous" alt="" aria-hidden draggable={false} style={style} onError={onError} />;
}

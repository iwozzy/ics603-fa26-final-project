import type { TimelinePosterProps } from './TimelinePoster';

const style = { position: 'absolute', top: 0, left: 0, width: '100%', height: '100%', objectFit: 'cover', display: 'block' } as const;

/**
 * A plain CORS-mode <img>: a canvas can read its pixels, so the movie details strip
 * samples this element instead of downloading the poster again.
 */
export function TimelinePoster({ uri, onError, posterRef }: TimelinePosterProps) {
  return <img ref={posterRef} src={uri} crossOrigin="anonymous" alt="" aria-hidden draggable={false} style={style} onError={onError} />;
}

import { useTheme } from './theme';
import { STRIP_HEIGHT } from './strip-style';

export { STRIP_HEIGHT };

// The lower edge fades into whatever is below the strip, so it blends into the modal in either theme.
const FADE = 'linear-gradient(to bottom, #000 80%, transparent)';

export function ThemedStrip({ gradient }: { gradient: string | null }) {
  const colors = useTheme();
  return <div data-testid="movie-details-strip" aria-hidden style={{ height: STRIP_HEIGHT, flexShrink: 0, backgroundColor: colors.surface, backgroundImage: gradient ?? undefined, maskImage: FADE, WebkitMaskImage: FADE }} />;
}

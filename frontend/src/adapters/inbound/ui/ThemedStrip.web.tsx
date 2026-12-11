import { useTheme } from './theme';
import { STRIP_HEIGHT } from './ThemedStrip';

export { STRIP_HEIGHT } from './ThemedStrip';

export function ThemedStrip({ gradient }: { gradient: string | null }) {
  const colors = useTheme();
  return <div data-testid="movie-details-strip" aria-hidden style={{ height: STRIP_HEIGHT, flexShrink: 0, backgroundColor: colors.surface, backgroundImage: gradient ?? undefined }} />;
}

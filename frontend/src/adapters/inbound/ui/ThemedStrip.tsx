import { View } from 'react-native';
import { useTheme } from './theme';

export const STRIP_HEIGHT = 8;

/** Native never samples posters, so the strip is always the neutral surface colour. */
export function ThemedStrip(_props: { gradient: string | null }) {
  const colors = useTheme();
  return <View testID="movie-details-strip" style={{ height: STRIP_HEIGHT, flexShrink: 0, backgroundColor: colors.surface }} />;
}

import { useState } from 'react';
import { StyleSheet, Text, View, useWindowDimensions } from 'react-native';
import type { MovieSummary } from '../../../domain/timeline';
import { TimelinePoster } from './TimelinePoster';
import { useThemedStyles, type ThemeColors } from './theme';

const months = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];

/** posterRef receives the loaded poster element (null when there is none), for the details strip. */
export function MovieRow({ movie, posterRef }: { movie: MovieSummary; posterRef?: (element: unknown) => void }) {
  const styles = useThemedStyles(createStyles);
  const { width } = useWindowDimensions();
  const posterWidth = Math.min(252, Math.max(112, width * 0.14));
  const [failedUrl, setFailedUrl] = useState<string | null>(null);
  const [year, month] = movie.releaseDate.split('-');
  return <View style={styles.row}>
    <View testID="poster-slot" aria-hidden style={[styles.poster, { width: posterWidth, height: posterWidth * 160 / 112 }]}>
      {movie.posterImageUrl && movie.posterImageUrl !== failedUrl &&
        <TimelinePoster uri={movie.posterImageUrl} posterRef={posterRef} onError={() => setFailedUrl(movie.posterImageUrl)} />}
    </View>
    <View style={styles.details}>
      <Text accessibilityRole="header" style={styles.title}>{movie.title}</Text>
      <Text style={styles.date}>{months[Number(month) - 1]}, {year}</Text>
      {movie.overview && <Text style={styles.overview}>{movie.overview}</Text>}
    </View>
  </View>;
}

const createStyles = (colors: ThemeColors) => StyleSheet.create({
  row: { width: '100%', maxWidth: 880, alignSelf: 'center', paddingVertical: 16, paddingHorizontal: 20, flexDirection: 'row', alignItems: 'center', gap: 20 },
  poster: { flexShrink: 0, overflow: 'hidden', borderRadius: 4, backgroundColor: colors.surface },
  details: { flex: 1, minWidth: 0, gap: 8 },
  title: { fontSize: 23, fontWeight: '600', color: colors.text },
  date: { fontSize: 15, color: colors.secondary },
  overview: { fontSize: 16, lineHeight: 23, color: colors.body },
});

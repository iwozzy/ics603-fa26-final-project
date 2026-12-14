import { useState } from 'react';
import { StyleSheet, Text, View, useWindowDimensions } from 'react-native';
import type { MovieSummary } from '../../../domain/timeline';
import { TimelinePoster } from './TimelinePoster';
import { NARROW_LAYOUT_WIDTH } from './layout';
import { DIVIDER_WIDTH, useThemedStyles, type ThemeColors } from './theme';
import { type } from './typography';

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
      <Text accessibilityRole="header" style={[styles.title, width < NARROW_LAYOUT_WIDTH && styles.narrowTitle]}>{movie.title}</Text>
      <Text style={styles.date}>{months[Number(month) - 1]}, {year}</Text>
      {movie.overview && <Text style={styles.overview}>{movie.overview}</Text>}
    </View>
  </View>;
}

const createStyles = (colors: ThemeColors) => StyleSheet.create({
  row: { width: '100%', maxWidth: 880, alignSelf: 'center', paddingVertical: 26, paddingHorizontal: 20, flexDirection: 'row', alignItems: 'center', gap: 28, borderBottomWidth: DIVIDER_WIDTH, borderBottomColor: colors.divider },
  poster: { flexShrink: 0, overflow: 'hidden', borderRadius: 2, backgroundColor: colors.surface },
  details: { flex: 1, minWidth: 0, gap: 10 },
  title: { ...type.timelineTitle, color: colors.text },
  narrowTitle: { fontSize: type.timelineTitleNarrow.fontSize, lineHeight: type.timelineTitleNarrow.lineHeight },
  date: { ...type.timelineDate, color: colors.muted },
  overview: { ...type.timelineOverview, color: colors.body },
});

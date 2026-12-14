import { useState, type ReactNode } from 'react';
import { Image, StyleSheet, Text, View } from 'react-native';
import type { MovieSearchCandidate } from '../../../domain/movie-search';
import { ActionBackdrop } from './ActionBackdrop';
import { DIVIDER_WIDTH, useThemedStyles, type ThemeColors } from './theme';
import { type } from './typography';

export function MovieSearchRow({ movie, actionGroup, actionsRevealed }: { movie: Pick<MovieSearchCandidate, 'title' | 'releaseDate' | 'posterImageUrl' | 'overview'>; actionGroup?: ReactNode; actionsRevealed?: boolean }) {
  const styles = useThemedStyles(createStyles);
  const [failed, setFailed] = useState(false);
  const overview = movie.overview?.replace(/\s+/g, ' ').trim();
  const metadata = [movie.releaseDate?.slice(0, 4) ?? null, overview].filter(value => value !== null && value !== undefined && value !== '').join(' · ');
  const usablePoster = movie.posterImageUrl && /^https?:\/\//.test(movie.posterImageUrl);
  return <View style={styles.row}>
    {usablePoster && !failed ? <Image testID="movie-search-poster" accessible={false} aria-hidden accessibilityElementsHidden importantForAccessibility="no-hide-descendants" source={{ uri: movie.posterImageUrl! }} style={styles.poster} onError={() => setFailed(true)} /> :
      <View testID="movie-search-poster-placeholder" accessible={false} aria-hidden style={[styles.poster, styles.placeholder]} />}
    <View style={styles.details}>
      <Text style={styles.title}>{movie.title}</Text>
      {metadata ? <Text testID="movie-search-metadata" numberOfLines={1} ellipsizeMode="tail" style={styles.metadata}>{metadata}</Text> : null}
    </View>
    {/* Overlaid at the right edge rather than reserving a column, so the details use the full width. */}
    {actionGroup ? <ActionBackdrop revealed={actionsRevealed ?? false}>{actionGroup}</ActionBackdrop> : null}
  </View>;
}
const createStyles = (colors: ThemeColors) => StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'flex-start', gap: 16, paddingVertical: 14, borderBottomWidth: DIVIDER_WIDTH, borderBottomColor: colors.divider },
  poster: { width: 46, height: 69, borderRadius: 2, flexShrink: 0 },
  placeholder: { backgroundColor: colors.surface },
  details: { flex: 1, minWidth: 0, gap: 4 },
  title: { ...type.rowTitle, color: colors.text },
  metadata: { ...type.rowMeta, color: colors.muted },
});

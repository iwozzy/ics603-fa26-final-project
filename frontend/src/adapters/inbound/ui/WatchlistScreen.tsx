import { useCallback } from 'react';
import { useFocusEffect } from 'expo-router';
import { ScrollView, StyleSheet, View } from 'react-native';
import { watchlistRowKey, type WatchlistMovie } from '../../../domain/watchlist';
import { MovieSearchRow } from './MovieSearchRow';
import { RevealActionList } from './RevealActionList';
import type { RevealAction } from './RevealActionRow';
import { useProfile } from './useProfile';
import { useThemedStyles, type ThemeColors } from './theme';

const REMOVE = 'Remove';
export default function WatchlistScreen() {
  const styles = useThemedStyles(createStyles);
  const { state: { watchlist: state }, refresh, remove, setSeen } = useProfile();
  useFocusEffect(useCallback(() => { void refresh(); }, [refresh]));
  const actionsFor = (movie: WatchlistMovie): readonly RevealAction[] => state.confirmed === null ? [] : [
    { kind: 'button', label: REMOVE, onActivate: () => { remove(movie); } },
    { kind: 'button', label: movie.seen ? 'Seen ✔' : 'Seen?', onActivate: () => { setSeen(movie, !movie.seen); } },
  ];
  return <ScrollView style={styles.background} contentContainerStyle={styles.page}><View style={styles.list}>
    <RevealActionList selectionMode="membership" items={state.movies} resultSetKey={state.confirmed ? 'watchlist' : 'unknown'}
      rowIdFor={movie => watchlistRowKey(movie)} testIdFor={movie => 'watchlist-movie-' + watchlistRowKey(movie)} actionsFor={actionsFor}
      renderContent={(movie, group) => <MovieSearchRow movie={movie} actionGroup={group} />}
      // Only Remove takes the row away; the seen toggle keeps focus where it is.
      restoreFocusAfter={(_movie, action) => action.label === REMOVE} />
  </View></ScrollView>;
}
const createStyles = (colors: ThemeColors) => StyleSheet.create({ background: { backgroundColor: colors.background }, page: { flexGrow: 1, alignItems: 'center', paddingHorizontal: 20, paddingTop: 120, paddingBottom: 40, backgroundColor: colors.background }, list: { width: '100%', maxWidth: 880 } });

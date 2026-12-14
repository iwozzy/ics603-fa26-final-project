import { useCallback, useState } from 'react';
import { useFocusEffect } from 'expo-router';
import { ScrollView, StyleSheet, View, useWindowDimensions } from 'react-native';
import { watchlistRowKey, type WatchlistMovie } from '../../../domain/watchlist';
import { EmptyListHint } from './EmptyListHint';
import { MovieSearchRow } from './MovieSearchRow';
import { RevealActionList } from './RevealActionList';
import { SuggestedPanel } from './SuggestedPanel';
import type { RevealAction } from './RevealActionRow';
import { useProfile } from './useProfile';
import { WatchlistTabs, type WatchlistTab } from './WatchlistTabs';
import { useThemedStyles, type ThemeColors } from './theme';

const TABS = ['saved', 'seen', 'suggested'] as const;
const HINTS = { saved: "A list of movies you've saved", seen: "A list of movies you've marked as seen" } as const;
export default function WatchlistScreen() {
  const styles = useThemedStyles(createStyles);
  const { width } = useWindowDimensions();
  const [selected, setSelected] = useState<WatchlistTab>('saved');
  const [routeActive, setRouteActive] = useState(true);
  const { state: { watchlist: state }, refresh, remove, setSeen } = useProfile();
  useFocusEffect(useCallback(() => { setRouteActive(true); void refresh(); return () => setRouteActive(false); }, [refresh]));
  const actionsFor = (movie: WatchlistMovie): readonly RevealAction[] => state.confirmed === null ? [] : [
    { kind: 'button', label: 'Remove', tone: 'secondary', onActivate: () => { remove(movie); } },
    { kind: 'button', ...(movie.seen ? { label: 'Seen', tone: 'done' as const } : { label: 'Seen?', tone: 'primary' as const }), onActivate: () => { setSeen(movie, !movie.seen); } },
  ];
  const list = (tab: 'saved' | 'seen') => { const items = state.movies.filter(movie => movie.seen === (tab === 'seen')); return <ScrollView style={styles.background} contentContainerStyle={styles.page}><View style={styles.list}>
    <RevealActionList active={routeActive && selected === tab} selectionMode="membership"
      items={items}
      resultSetKey={state.confirmed ? 'watchlist-' + tab : 'unknown'}
      rowIdFor={movie => watchlistRowKey(movie)} testIdFor={movie => 'watchlist-movie-' + watchlistRowKey(movie)} actionsFor={actionsFor}
      renderContent={(movie, group, revealed) => <MovieSearchRow movie={movie} actionGroup={group} actionsRevealed={revealed} />}
      // Remove and either seen toggle take the row off this tab, so focus moves to the list.
      restoreFocusAfter={() => true} />
    {state.confirmed !== null && items.length === 0 ? <EmptyListHint text={HINTS[tab]} /> : null}
  </View></ScrollView>; };
  return <View style={[styles.screen, { paddingTop: width < 600 ? 56 : 120 }]}>
    <WatchlistTabs selected={selected} onSelect={setSelected} />
    {TABS.map(tab => <View key={tab} nativeID={'watchlist-panel-' + tab} testID={'watchlist-panel-' + tab} role="tabpanel"
      aria-labelledby={'watchlist-tab-' + tab} aria-hidden={selected !== tab || !routeActive}
      accessibilityElementsHidden={selected !== tab || !routeActive} importantForAccessibility={selected === tab && routeActive ? 'auto' : 'no-hide-descendants'}
      style={[styles.panel, selected !== tab && styles.hidden]}>
      {tab === 'suggested' ? <ScrollView style={styles.background} contentContainerStyle={styles.page}><SuggestedPanel active={routeActive && selected === tab} /></ScrollView> : list(tab)}
    </View>)}
  </View>;
}
const createStyles = (colors: ThemeColors) => StyleSheet.create({
  screen: { flex: 1, minHeight: 0, backgroundColor: colors.background }, panel: { flex: 1, minHeight: 0 }, hidden: { display: 'none' },
  background: { backgroundColor: colors.background }, page: { flexGrow: 1, alignItems: 'center', paddingHorizontal: 20, paddingBottom: 40, backgroundColor: colors.background },
  list: { width: '100%', maxWidth: 880 },
});

import { StyleSheet, View, useWindowDimensions } from 'react-native';
import { TabBar } from './TabBar';
export type WatchlistTab = 'saved' | 'seen' | 'suggested';
const tabs = [{ key: 'saved', label: 'Saved' }, { key: 'seen', label: 'Seen' }, { key: 'suggested', label: 'Suggested' }] as const;
// Three large labels overflow phone widths (332 px at 320), so narrow screens use the compact bar.
const COMPACT_BELOW = 400;
export function WatchlistTabs({ selected, onSelect }: { selected: WatchlistTab; onSelect(tab: WatchlistTab): void }) {
  const { width } = useWindowDimensions();
  return <View style={styles.container}>
    <TabBar<WatchlistTab> tabs={tabs} selected={selected} onSelect={onSelect} label="Watchlist" idPrefix="watchlist" size={width < COMPACT_BELOW ? 'compact' : 'large'} />
  </View>;
}
const styles = StyleSheet.create({ container: { alignItems: 'center', marginBottom: 32, paddingHorizontal: 20 } });

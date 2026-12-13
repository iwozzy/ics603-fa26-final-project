import { StyleSheet, View, useWindowDimensions } from 'react-native';
import { TabBar } from './TabBar';
export type WatchlistTab = 'saved' | 'seen' | 'suggested';
const tabs = [{ key: 'saved', label: 'Saved' }, { key: 'seen', label: 'Seen' }, { key: 'suggested', label: 'Suggested' }] as const;
// Same large style as Search. At 28 px the bar needs 332 px with its padding, so the narrowest phones get smaller labels.
const SMALLER_BELOW = 360;
const SMALLER_FONT_SIZE = 24;
export function WatchlistTabs({ selected, onSelect }: { selected: WatchlistTab; onSelect(tab: WatchlistTab): void }) {
  const { width } = useWindowDimensions();
  return <View style={styles.container}>
    <TabBar<WatchlistTab> tabs={tabs} selected={selected} onSelect={onSelect} label="Watchlist" idPrefix="watchlist" size="large" fontSize={width < SMALLER_BELOW ? SMALLER_FONT_SIZE : undefined} />
  </View>;
}
const styles = StyleSheet.create({ container: { alignItems: 'center', marginBottom: 32, paddingHorizontal: 20 } });

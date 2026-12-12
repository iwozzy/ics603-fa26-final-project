import { StyleSheet, View } from 'react-native';
import { TabBar } from './TabBar';
export type SearchTab = 'people' | 'movies';
const tabs = [{ key: 'people', label: 'Cast & Crew' }, { key: 'movies', label: 'Movies' }] as const;
export function SearchTabs({ selected, onSelect }: { selected: SearchTab; onSelect(tab: SearchTab): void }) {
  return <View style={styles.container}>
    <TabBar<SearchTab> tabs={tabs} selected={selected} onSelect={onSelect} label="Search" idPrefix="search" size="large" />
  </View>;
}
const styles = StyleSheet.create({ container: { alignItems: 'center', marginBottom: 32, paddingHorizontal: 20 } });

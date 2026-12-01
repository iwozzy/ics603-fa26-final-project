import { useCallback, useState } from 'react';
import { useFocusEffect } from 'expo-router';
import { StyleSheet, View, useWindowDimensions } from 'react-native';
import SearchPeopleScreen from './SearchPeopleScreen';
import SearchMoviesScreen from './SearchMoviesScreen';
import { SearchTabs, type SearchTab } from './SearchTabs';
import { useThemedStyles, type ThemeColors } from './theme';
export default function SearchScreen() {
  const [selected, setSelected] = useState<SearchTab>('people');
  const [routeActive, setRouteActive] = useState(true);
  useFocusEffect(useCallback(() => { setRouteActive(true); return () => setRouteActive(false); }, []));
  const { width } = useWindowDimensions();
  const styles = useThemedStyles(createStyles);
  return <View style={[styles.page, { paddingTop: width < 600 ? 56 : 120 }]}>
    <SearchTabs selected={selected} onSelect={setSelected} />
    {(['people', 'movies'] as const).map(tab => <View key={tab} nativeID={'search-panel-' + tab} role="tabpanel"
      aria-labelledby={'search-tab-' + tab} aria-hidden={selected !== tab || !routeActive}
      accessibilityElementsHidden={selected !== tab || !routeActive} importantForAccessibility={selected === tab && routeActive ? 'auto' : 'no-hide-descendants'}
      style={[styles.panel, selected !== tab && styles.hidden]}>
      {tab === 'people' ? <SearchPeopleScreen active={routeActive && selected === tab} /> : <SearchMoviesScreen active={routeActive && selected === tab} />}
    </View>)}
  </View>;
}
const createStyles = (colors: ThemeColors) => StyleSheet.create({
  page: { flex: 1, minHeight: 0, backgroundColor: colors.background }, panel: { flex: 1, minHeight: 0 }, hidden: { display: 'none' },
});

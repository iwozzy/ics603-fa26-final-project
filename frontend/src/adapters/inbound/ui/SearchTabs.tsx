import { useRef, useState, type ComponentRef, type KeyboardEvent } from 'react';
import { Platform, Pressable, StyleSheet, Text, View } from 'react-native';
import { useThemedStyles, type ThemeColors } from './theme';
export type SearchTab = 'people' | 'movies';
export function SearchTabs({ selected, onSelect }: { selected: SearchTab; onSelect(tab: SearchTab): void }) {
  const styles = useThemedStyles(createStyles);
  const [focused, setFocused] = useState<SearchTab | null>(null);
  const people = useRef<ComponentRef<typeof Pressable>>(null);
  const movies = useRef<ComponentRef<typeof Pressable>>(null);
  const keyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    let next: SearchTab;
    if (event.key === ' ') {
      const id = (event.target as HTMLElement).closest('[role="tab"]')?.id;
      if (id !== 'search-tab-people' && id !== 'search-tab-movies') return;
      next = id === 'search-tab-people' ? 'people' : 'movies';
    }
    else if (event.key === 'Home') next = 'people';
    else if (event.key === 'End') next = 'movies';
    else if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') next = selected === 'people' ? 'movies' : 'people';
    else return;
    event.preventDefault(); onSelect(next);
    ((next === 'people' ? people : movies).current as unknown as { focus?(): void } | null)?.focus?.();
  };
  const tabs = (['people', 'movies'] as const).map(tab => <Pressable key={tab} ref={tab === 'people' ? people : movies}
    nativeID={'search-tab-' + tab} accessibilityRole="tab" aria-selected={selected === tab} accessibilityState={{ selected: selected === tab }}
    aria-controls={'search-panel-' + tab} tabIndex={selected === tab ? 0 : -1}
    onPress={() => onSelect(tab)}
    onFocus={() => setFocused(Platform.OS !== 'web' || document.activeElement?.matches(':focus-visible') ? tab : null)}
    onBlur={() => setFocused(null)}
    style={[styles.tab, selected === tab && styles.selected, focused === tab && styles.focused]}>
    <Text style={[styles.label, selected === tab && styles.selectedLabel]}>{tab === 'people' ? 'Cast & Crew' : 'Movies'}</Text>
  </Pressable>);
  return <View style={styles.container}>{Platform.OS === 'web' ? <div role="tablist" aria-label="Search" onKeyDown={keyDown} onPointerDown={() => setFocused(null)} style={{ display: 'flex', gap: 24 }}>{tabs}</div> : <View accessibilityRole="tablist" accessibilityLabel="Search" style={styles.tabs}>{tabs}</View>}</View>;
}
const createStyles = (colors: ThemeColors) => StyleSheet.create({
  container: { alignItems: 'center', marginBottom: 32, paddingHorizontal: 20 },
  tabs: { flexDirection: 'row', gap: 24 },
  tab: { minHeight: 44, justifyContent: 'center', paddingHorizontal: 4, paddingBottom: 7, borderBottomWidth: 2, borderBottomColor: 'transparent', borderRadius: 2, outlineWidth: 0 },
  selected: { borderBottomColor: colors.body },
  focused: { outlineColor: colors.focus, outlineStyle: 'solid', outlineWidth: 2 },
  label: { fontSize: 28, fontWeight: '400', color: colors.muted },
  selectedLabel: { fontWeight: '600', color: colors.heading },
});

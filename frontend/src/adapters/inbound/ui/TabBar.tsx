import { useRef, useState, type ComponentRef, type KeyboardEvent } from 'react';
import { Platform, Pressable, StyleSheet, Text, View } from 'react-native';
import { useThemedStyles, type ThemeColors } from './theme';

export interface TabBarProps<T extends string> {
  readonly tabs: readonly { readonly key: T; readonly label: string }[];
  readonly selected: T;
  onSelect(tab: T): void;
  /** Accessible name of the tablist. */
  readonly label: string;
  /** Tabs get `${idPrefix}-tab-${key}` and control `${idPrefix}-panel-${key}`. */
  readonly idPrefix: string;
  readonly size: 'large' | 'compact';
  /** Overrides the large label's 28 px font size, for screens too narrow for it. */
  readonly fontSize?: number;
}

/** ARIA tabs with a roving tab stop: arrows wrap, Home/End jump, Space selects the focused tab. */
export function TabBar<T extends string>({ tabs, selected, onSelect, label, idPrefix, size, fontSize }: TabBarProps<T>) {
  const styles = useThemedStyles(createStyles);
  const [focused, setFocused] = useState<T | null>(null);
  const refs = useRef(new Map<T, ComponentRef<typeof Pressable> | null>());
  const tabId = (key: T) => idPrefix + '-tab-' + key;
  const keyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const index = Math.max(0, tabs.findIndex(tab => tab.key === selected));
    let next: T;
    if (event.key === ' ') {
      const id = (event.target as HTMLElement).closest('[role="tab"]')?.id;
      const target = tabs.find(tab => tabId(tab.key) === id);
      if (!target) return;
      next = target.key;
    }
    else if (event.key === 'Home') next = tabs[0].key;
    else if (event.key === 'End') next = tabs[tabs.length - 1].key;
    else if (event.key === 'ArrowRight') next = tabs[(index + 1) % tabs.length].key;
    else if (event.key === 'ArrowLeft') next = tabs[(index - 1 + tabs.length) % tabs.length].key;
    else return;
    event.preventDefault(); onSelect(next);
    (refs.current.get(next) as unknown as { focus?(): void } | null | undefined)?.focus?.();
  };
  const compact = size === 'compact';
  const gap = compact ? 20 : 24;
  const items = tabs.map(({ key, label: text }) => <Pressable key={key} ref={node => { refs.current.set(key, node); }}
    nativeID={tabId(key)} accessibilityRole="tab" aria-selected={selected === key} accessibilityState={{ selected: selected === key }}
    aria-controls={idPrefix + '-panel-' + key} tabIndex={selected === key ? 0 : -1}
    onPress={() => onSelect(key)}
    onFocus={() => setFocused(Platform.OS !== 'web' || document.activeElement?.matches(':focus-visible') ? key : null)}
    onBlur={() => setFocused(null)}
    style={[styles.tab, compact && styles.compactTab, selected === key && styles.selected, focused === key && styles.focused]}>
    <Text style={[compact ? styles.compactLabel : styles.label, !compact && fontSize !== undefined && { fontSize }, selected === key && styles.selectedLabel]}>{text}</Text>
  </Pressable>);
  return Platform.OS === 'web'
    ? <div role="tablist" aria-label={label} onKeyDown={keyDown} onPointerDown={() => setFocused(null)} style={{ display: 'flex', gap }}>{items}</div>
    : <View accessibilityRole="tablist" accessibilityLabel={label} style={[styles.tabs, { gap }]}>{items}</View>;
}

const createStyles = (colors: ThemeColors) => StyleSheet.create({
  tabs: { flexDirection: 'row' },
  tab: { minHeight: 44, justifyContent: 'center', paddingHorizontal: 4, paddingBottom: 7, borderBottomWidth: 2, borderBottomColor: 'transparent', borderRadius: 2, outlineWidth: 0 },
  compactTab: { paddingBottom: 5 },
  selected: { borderBottomColor: colors.body },
  focused: { outlineColor: colors.focus, outlineStyle: 'solid', outlineWidth: 2 },
  label: { fontSize: 28, fontWeight: '400', color: colors.muted },
  compactLabel: { fontSize: 15, fontWeight: '400', letterSpacing: 1, textTransform: 'uppercase', color: colors.muted },
  selectedLabel: { fontWeight: '600', color: colors.heading },
});

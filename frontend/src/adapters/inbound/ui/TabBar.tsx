import { useRef, useState, type ComponentRef, type KeyboardEvent } from 'react';
import { Platform, Pressable, StyleSheet, Text, View } from 'react-native';
import { useNarrowLayout } from './layout';
import { SelectionMark } from './SelectionMark';
import { useThemedStyles, type ThemeColors } from './theme';
import { type } from './typography';

export interface TabBarProps<T extends string> {
  readonly tabs: readonly { readonly key: T; readonly label: string }[];
  readonly selected: T;
  onSelect(tab: T): void;
  /** Accessible name of the tablist. */
  readonly label: string;
  /** Tabs get `${idPrefix}-tab-${key}` and control `${idPrefix}-panel-${key}`. */
  readonly idPrefix: string;
  readonly size: 'large' | 'compact';
  /** Overrides the large serif label's size, for screens too narrow for it. */
  readonly fontSize?: number;
}

/** ARIA tabs with a roving tab stop: arrows wrap, Home/End jump, Space selects the focused tab. */
export function TabBar<T extends string>({ tabs, selected, onSelect, label, idPrefix, size, fontSize }: TabBarProps<T>) {
  const styles = useThemedStyles(createStyles);
  const narrow = useNarrowLayout();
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
    style={[styles.tab, compact && styles.compactTab, focused === key && styles.focused]}>
    <Text style={compact
      ? [styles.compactLabel, selected === key && styles.compactSelectedLabel]
      : [styles.label, narrow && styles.narrowLabel, fontSize !== undefined && { fontSize }, selected === key && styles.selectedLabel]}>{text}</Text>
    {selected === key && <SelectionMark width={compact ? 16 : 22} placement="below" />}
  </Pressable>);
  return Platform.OS === 'web'
    ? <div role="tablist" aria-label={label} onKeyDown={keyDown} onPointerDown={() => setFocused(null)} style={{ display: 'flex', gap }}>{items}</div>
    : <View accessibilityRole="tablist" accessibilityLabel={label} style={[styles.tabs, { gap }]}>{items}</View>;
}

const createStyles = (colors: ThemeColors) => StyleSheet.create({
  tabs: { flexDirection: 'row' },
  // The bottom padding holds the selection line: about 12px under a large label, 8px under a compact one.
  tab: { minHeight: 44, justifyContent: 'center', paddingHorizontal: 4, paddingBottom: 14, borderRadius: 2, outlineStyle: 'solid', outlineWidth: 0 },
  compactTab: { paddingBottom: 10 },
  focused: { outlineColor: colors.focus, outlineStyle: 'solid', outlineWidth: 2 },
  label: { ...type.tabLarge, color: colors.muted },
  narrowLabel: { fontSize: type.tabLargeNarrow.fontSize },
  selectedLabel: { color: colors.heading },
  compactLabel: { ...type.tabCompact, color: colors.muted },
  compactSelectedLabel: { ...type.tabCompactSelected, color: colors.heading },
});

import { useEffect, useRef, useState, type ComponentRef } from 'react';
import { ActivityIndicator, Animated, Platform, Pressable, StyleSheet, Text, TextInput, View } from 'react-native';
import { useNarrowLayout } from './layout';
import { useTheme, useThemedStyles, type ThemeColors } from './theme';

interface Props {
  draft: string;
  searching: boolean;
  onChange(value: string): void;
  onSubmit(): void;
  onClear(): void;
}

const MAX_WIDTH = 360;
const BUTTON = 40;
const PADDING = 6;
const BORDER = 2;
const BAR_INSET = 20;
/** The collapsed field is exactly the search button inside its padding and border. */
const COLLAPSED_WIDTH = BUTTON + 2 * (PADDING + BORDER);
const REVEAL_MS = 180;
const TRANSPARENT = 'rgba(0, 0, 0, 0)';

type Part = 'input' | 'clear' | 'search';

/**
 * The Search tab's field, button and spinner, without attachments, plus a clear button.
 * In the narrow layout it floats over the list and collapses to the search button: the
 * button reveals the field, and a press or focus outside it hides it again. The draft
 * lives in the store either way.
 */
export function TimelineSearchField({ draft, searching, onChange, onSubmit, onClear }: Props) {
  const colors = useTheme();
  const styles = useThemedStyles(createStyles);
  const narrow = useNarrowLayout();
  const input = useRef<ComponentRef<typeof TextInput>>(null);
  const field = useRef<ComponentRef<typeof View>>(null);
  const [focus, setFocus] = useState<ReadonlySet<Part>>(new Set());
  const [revealed, setRevealed] = useState(false);
  // In the narrow layout the input row stays laid out until the collapse animation ends.
  const [entryShown, setEntryShown] = useState(false);
  const [available, setAvailable] = useState(MAX_WIDTH);
  const expanded = !narrow || revealed;
  const [progress] = useState(() => new Animated.Value(expanded ? 1 : 0));

  useEffect(() => {
    Animated.timing(progress, { toValue: expanded ? 1 : 0, duration: REVEAL_MS, useNativeDriver: false })
      .start(({ finished }) => { if (finished && !expanded) setEntryShown(false); });
  }, [expanded, progress]);
  useEffect(() => { if (narrow && revealed) input.current?.focus(); }, [narrow, revealed]);
  useEffect(() => {
    if (Platform.OS !== 'web' || !narrow || !revealed) return;
    // RN Web host refs are DOM nodes. Safari does not focus a pressed button, so
    // "outside" is decided by where the press or focus lands, not by blur.
    const node = field.current as unknown as Node | null;
    const outside = (event: Event) => {
      if (node && event.target instanceof Node && !node.contains(event.target)) setRevealed(false);
    };
    document.addEventListener('pointerdown', outside, true);
    document.addEventListener('focusin', outside);
    return () => {
      document.removeEventListener('pointerdown', outside, true);
      document.removeEventListener('focusin', outside);
    };
  }, [narrow, revealed]);

  const focused = (part: Part) => () => setFocus(parts => new Set(parts).add(part));
  const blurred = (part: Part) => () => {
    setFocus(parts => { const next = new Set(parts); next.delete(part); return next; });
    // Natively, pressing the field's buttons keeps the input focused; a tap on the
    // list dismisses the keyboard and blurs it.
    if (part === 'input' && Platform.OS !== 'web') setRevealed(false);
  };
  const clear = () => { onClear(); input.current?.focus(); };
  const press = () => {
    if (expanded) return onSubmit();
    setEntryShown(true);
    setRevealed(true);
  };

  const width = narrow
    ? progress.interpolate({ inputRange: [0, 1], outputRange: [COLLAPSED_WIDTH, Math.max(COLLAPSED_WIDTH, Math.min(available, MAX_WIDTH))] })
    : undefined;
  const borderColor = narrow
    ? progress.interpolate({ inputRange: [0, 1], outputRange: [TRANSPARENT, focus.has('input') ? colors.focus : colors.border] })
    : undefined;
  // Floating over movies, the open field needs its own background; collapsed, only the button shows.
  const backgroundColor = narrow
    ? progress.interpolate({ inputRange: [0, 1], outputRange: [TRANSPARENT, colors.background] })
    : undefined;
  // A collapsed field's input and clear button are out of reach of focus and assistive technology.
  const hidden = expanded ? {} : { accessibilityElementsHidden: true, importantForAccessibility: 'no-hide-descendants' as const, 'aria-hidden': true, focusable: false };
  return <View testID="timeline-search-bar" style={[styles.bar, narrow && styles.floating]}
    onLayout={event => setAvailable(event.nativeEvent.layout.width - 2 * BAR_INSET)}>
    <Animated.View ref={field} testID="timeline-search-field"
      style={[styles.field, focus.has('input') && styles.focused, narrow && { width, borderColor, backgroundColor }, narrow && expanded && styles.raised]}>
      <View style={[styles.entry, narrow && !expanded && !entryShown && styles.gone]} {...hidden}>
        <TextInput ref={input} accessibilityLabel="Search timeline" placeholder="Search for movies by storyline"
          placeholderTextColor={colors.placeholder} value={draft} onChangeText={onChange} maxLength={500}
          onFocus={focused('input')} onBlur={blurred('input')} style={styles.input}
          returnKeyType="search" blurOnSubmit={false} autoCapitalize="none" onSubmitEditing={event => {
            const native = event.nativeEvent as { isComposing?: boolean; keyCode?: number };
            if (!native.isComposing && native.keyCode !== 229) onSubmit();
          }} />
        {draft ? <Pressable accessibilityRole="button" accessibilityLabel="Clear search" onPress={clear}
          onFocus={focused('clear')} onBlur={blurred('clear')}
          style={[styles.clear, focus.has('clear') && styles.buttonFocused]}>
          <Text style={styles.clearText} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">×</Text>
        </Pressable> : null}
      </View>
      <Pressable accessibilityRole="button" accessibilityLabel={expanded ? 'Search' : 'Open search'} aria-busy={searching}
        accessibilityState={{ busy: searching, disabled: searching && expanded }} disabled={searching && expanded} onPress={press}
        onFocus={focused('search')} onBlur={blurred('search')}
        style={[styles.search, narrow && !expanded && styles.raised, focus.has('search') && styles.buttonFocused]}>
        {searching
          ? <ActivityIndicator testID="timeline-search-spinner" color={colors.spinner} accessibilityElementsHidden importantForAccessibility="no-hide-descendants" />
          : <View accessible={false} style={styles.icon}><View style={styles.lens} /><View style={styles.handle} /></View>}
      </Pressable>
    </Animated.View>
  </View>;
}

const createStyles = (colors: ThemeColors) => StyleSheet.create({
  bar: { flexDirection: 'row', justifyContent: 'flex-end', paddingHorizontal: BAR_INSET, paddingTop: 12, paddingBottom: 8, backgroundColor: colors.background },
  // Takes no space above the list, and lets presses beside the field reach it.
  floating: { position: 'absolute', top: 0, left: 0, right: 0, zIndex: 1, backgroundColor: TRANSPARENT, pointerEvents: 'box-none' },
  raised: { boxShadow: '0 2px 8px rgba(0, 0, 0, 0.18)' },
  field: { flexDirection: 'row', alignItems: 'center', width: '100%', maxWidth: MAX_WIDTH, borderWidth: BORDER, borderColor: colors.border, borderRadius: 16, padding: PADDING, gap: 4, overflow: 'hidden' },
  focused: { borderColor: colors.focus },
  entry: { flex: 1, minWidth: 0, flexDirection: 'row', alignItems: 'center', gap: 4 },
  gone: { display: 'none' },
  input: { flex: 1, minWidth: 0, fontSize: 16, padding: 8, color: colors.text, outlineStyle: 'solid', outlineWidth: 0 },
  clear: { width: 28, height: 28, borderRadius: 14, alignItems: 'center', justifyContent: 'center', borderWidth: 2, borderColor: 'transparent' },
  clearText: { color: colors.icon, fontSize: 18, lineHeight: 20 },
  search: { width: BUTTON, height: BUTTON, borderRadius: BUTTON / 2, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.button, borderWidth: 2, borderColor: 'transparent' },
  buttonFocused: { borderColor: colors.focus },
  icon: { width: 23, height: 23 },
  lens: { width: 16, height: 16, borderWidth: 2, borderColor: colors.icon, borderRadius: 8 },
  handle: { position: 'absolute', width: 10, height: 2, backgroundColor: colors.icon, left: 13, top: 17, transform: [{ rotate: '45deg' }] },
});

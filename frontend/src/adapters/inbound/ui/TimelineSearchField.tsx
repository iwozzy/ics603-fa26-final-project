import { useRef, useState, type ComponentRef } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, Text, TextInput, View } from 'react-native';
import { useTheme, useThemedStyles, type ThemeColors } from './theme';

interface Props {
  draft: string;
  searching: boolean;
  onChange(value: string): void;
  onSubmit(): void;
  onClear(): void;
}

/** The Search tab's field, button and spinner, without attachments, plus a clear button. */
export function TimelineSearchField({ draft, searching, onChange, onSubmit, onClear }: Props) {
  const colors = useTheme();
  const styles = useThemedStyles(createStyles);
  const input = useRef<ComponentRef<typeof TextInput>>(null);
  const [focused, setFocused] = useState(false);
  const [buttonFocused, setButtonFocused] = useState(false);
  const [clearFocused, setClearFocused] = useState(false);
  const clear = () => { onClear(); input.current?.focus(); };
  return <View style={styles.bar}>
    <View style={[styles.field, focused && styles.focused]}>
      <TextInput ref={input} accessibilityLabel="Search timeline" placeholder="Search for movies by story line"
        placeholderTextColor={colors.placeholder} value={draft} onChangeText={onChange} maxLength={500}
        onFocus={() => setFocused(true)} onBlur={() => setFocused(false)} style={styles.input}
        returnKeyType="search" blurOnSubmit={false} autoCapitalize="none" onSubmitEditing={event => {
          const native = event.nativeEvent as { isComposing?: boolean; keyCode?: number };
          if (!native.isComposing && native.keyCode !== 229) onSubmit();
        }} />
      {draft ? <Pressable accessibilityRole="button" accessibilityLabel="Clear search" onPress={clear}
        onFocus={() => setClearFocused(true)} onBlur={() => setClearFocused(false)}
        style={[styles.clear, clearFocused && styles.buttonFocused]}>
        <Text style={styles.clearText} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">×</Text>
      </Pressable> : null}
      <Pressable accessibilityRole="button" accessibilityLabel="Search" aria-busy={searching}
        accessibilityState={{ busy: searching, disabled: searching }} disabled={searching} onPress={onSubmit}
        onFocus={() => setButtonFocused(true)} onBlur={() => setButtonFocused(false)}
        style={[styles.search, buttonFocused && styles.buttonFocused]}>
        {searching
          ? <ActivityIndicator testID="timeline-search-spinner" color={colors.spinner} accessibilityElementsHidden importantForAccessibility="no-hide-descendants" />
          : <View accessible={false} style={styles.icon}><View style={styles.lens} /><View style={styles.handle} /></View>}
      </Pressable>
    </View>
  </View>;
}

const createStyles = (colors: ThemeColors) => StyleSheet.create({
  bar: { flexDirection: 'row', justifyContent: 'flex-end', paddingHorizontal: 20, paddingTop: 12, paddingBottom: 8, backgroundColor: colors.background },
  field: { flexDirection: 'row', alignItems: 'center', width: '100%', maxWidth: 440, borderWidth: 2, borderColor: colors.border, borderRadius: 16, padding: 6, gap: 4 },
  focused: { borderColor: colors.focus },
  input: { flex: 1, minWidth: 0, fontSize: 16, padding: 8, color: colors.text, outlineStyle: 'solid', outlineWidth: 0 },
  clear: { width: 28, height: 28, borderRadius: 14, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.surface, borderWidth: 2, borderColor: 'transparent' },
  clearText: { color: colors.icon, fontSize: 18, lineHeight: 20 },
  search: { width: 40, height: 40, borderRadius: 20, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.button, borderWidth: 2, borderColor: 'transparent' },
  buttonFocused: { borderColor: colors.focus },
  icon: { width: 23, height: 23 },
  lens: { width: 16, height: 16, borderWidth: 2, borderColor: colors.icon, borderRadius: 8 },
  handle: { position: 'absolute', width: 10, height: 2, backgroundColor: colors.icon, left: 13, top: 17, transform: [{ rotate: '45deg' }] },
});

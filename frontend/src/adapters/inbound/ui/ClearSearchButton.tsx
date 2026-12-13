import { useState } from 'react';
import { Pressable, StyleSheet, Text } from 'react-native';
import { useThemedStyles, type ThemeColors } from './theme';

/** The × that empties a search field; the caller decides when it shows and puts focus back. */
export function ClearSearchButton({ onPress }: { onPress(): void }) {
  const styles = useThemedStyles(createStyles);
  const [focused, setFocused] = useState(false);
  return <Pressable accessibilityRole="button" accessibilityLabel="Clear search" onPress={onPress}
    onFocus={() => setFocused(true)} onBlur={() => setFocused(false)}
    style={[styles.clear, focused && styles.focused]}>
    <Text style={styles.clearText} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">×</Text>
  </Pressable>;
}

const createStyles = (colors: ThemeColors) => StyleSheet.create({
  clear: { width: 28, height: 28, borderRadius: 14, alignItems: 'center', justifyContent: 'center', borderWidth: 2, borderColor: 'transparent' },
  focused: { borderColor: colors.focus },
  clearText: { color: colors.icon, fontSize: 18, lineHeight: 20 },
});

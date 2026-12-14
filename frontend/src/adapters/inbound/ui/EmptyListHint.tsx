import { StyleSheet, Text, View, type StyleProp, type ViewStyle } from 'react-native';
import { useThemedStyles, type ThemeColors } from './theme';

/**
 * Faint, centred, debossed text where a list's first row would be, once the list is known to be empty.
 * `style` insets it to match the rows of a list that pads them itself.
 */
export function EmptyListHint({ text, style }: { text: string; style?: StyleProp<ViewStyle> }) {
  const styles = useThemedStyles(createStyles);
  return <View style={[styles.hint, style]}><Text style={styles.text}>{text}</Text></View>;
}

const createStyles = (colors: ThemeColors) => StyleSheet.create({
  // Rows pad 14 above and below their content; the hint lines up with the first one.
  hint: { paddingVertical: 14 },
  // Centred, faint and debossed: a thin shadow along the top edge reads as pressed into the page.
  text: { color: colors.emptyHint, fontSize: 15, lineHeight: 23, textAlign: 'center', textShadowColor: colors.emptyHintShadow, textShadowOffset: { width: 0, height: -1 }, textShadowRadius: 0 },
});

import { useMemo } from 'react';
import { StyleSheet, Text, type TextStyle, type ViewStyle } from 'react-native';
import { useTheme, useThemedStyles, type ThemeColors } from './theme';
import { type } from './typography';

/** primary: do it (filled ink). secondary: second choice (outlined). done: done, press to undo (outlined, gold ✓). */
export type PillTone = 'primary' | 'secondary' | 'done';
/** A status is done and only a label: plain muted text with a gold ✓. */
type LabelTone = PillTone | 'status';

const CHECK = '✓';
const checked = (tone: LabelTone) => tone === 'done' || tone === 'status';

/** The accessible name matches the visible text, check included. */
export function accessibleName(label: string, tone: LabelTone): string {
  return checked(tone) ? label + ' ' + CHECK : label;
}

export interface PillStyles {
  /** The pressable: a 44px hit area around the smaller visible pill. */
  hit: ViewStyle;
  pill(tone: PillTone): ViewStyle;
  label(tone: PillTone): TextStyle;
  status: ViewStyle;
  statusLabel: TextStyle;
  /** Keyboard focus on a pill: a 2px gold border (padding shrinks by 1px so nothing moves). */
  focused: ViewStyle;
  /** Keyboard focus on a status, which has no border: a 2px gold ring. */
  statusFocused: ViewStyle;
}

const createStyles = (colors: ThemeColors) => StyleSheet.create({
  // A solid zero-width outline: the browser's own ring would double the gold one.
  hit: { minHeight: 44, justifyContent: 'center', outlineStyle: 'solid', outlineWidth: 0 },
  pill: { borderRadius: 999, paddingVertical: 7, paddingHorizontal: 15, borderWidth: 1, borderColor: colors.text, backgroundColor: 'transparent' },
  primary: { backgroundColor: colors.text },
  label: { ...type.pill, color: colors.text },
  primaryLabel: { color: colors.background },
  status: { paddingVertical: 7, paddingHorizontal: 6, borderRadius: 999 },
  statusLabel: { ...type.pill, color: colors.muted },
  focused: { borderColor: colors.focus, borderWidth: 2, paddingVertical: 6, paddingHorizontal: 14 },
  statusFocused: { outlineColor: colors.focus, outlineStyle: 'solid', outlineWidth: 2, borderRadius: 999 },
});

export function usePillStyles(): PillStyles {
  const styles = useThemedStyles(createStyles);
  return useMemo(() => ({
    hit: styles.hit,
    pill: tone => tone === 'primary' ? { ...styles.pill, ...styles.primary } : styles.pill,
    label: tone => tone === 'primary' ? { ...styles.label, ...styles.primaryLabel } : styles.label,
    status: styles.status,
    statusLabel: styles.statusLabel,
    focused: styles.focused,
    statusFocused: styles.statusFocused,
  }), [styles]);
}

/** A pill's or status's text; done states end with a gold ✓. */
export function PillLabel({ label, tone }: { label: string; tone: LabelTone }) {
  const styles = usePillStyles();
  const colors = useTheme();
  return <Text style={tone === 'status' ? styles.statusLabel : styles.label(tone)}>
    {label}{checked(tone) && <Text style={{ color: colors.accent }}>{' ' + CHECK}</Text>}
  </Text>;
}

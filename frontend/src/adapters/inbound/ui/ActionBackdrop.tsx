import type { ReactNode } from 'react';
import { StyleSheet, View } from 'react-native';
import { useThemedStyles, type ThemeColors } from './theme';

/**
 * Holds a row's action group over the row's right edge, so the row's details use the full width.
 * Natively it is a solid patch of page background; the web draws a fade (ActionBackdrop.web).
 * Hidden, it is invisible and lets presses through.
 */
export function ActionBackdrop({ revealed, children }: { revealed: boolean; children: ReactNode }) {
  const styles = useThemedStyles(createStyles);
  return <View testID="action-backdrop" style={[styles.backdrop, { opacity: revealed ? 1 : 0, pointerEvents: revealed ? 'box-none' : 'none' }]}>{children}</View>;
}

const createStyles = (colors: ThemeColors) => StyleSheet.create({
  backdrop: { position: 'absolute', top: 0, bottom: 0, right: 0, flexDirection: 'row', alignItems: 'center', paddingLeft: 12, backgroundColor: colors.background },
});

import { Image, Modal, Pressable, StyleSheet, Text, View, useWindowDimensions } from 'react-native';
import { useThemedStyles, type ThemeColors } from './theme';
import { type } from './typography';

const LOGO_HEIGHT = 16;
/** The logo's viewBox is 273.42 × 35.52. */
const LOGO_WIDTH = LOGO_HEIGHT * 273.42 / 35.52;

/** Credits TMDB with its logo and notice; dismissed by the backdrop or Escape/back. */
export function AboutModal({ onClose }: { onClose(): void }) {
  const styles = useThemedStyles(createStyles);
  const window = useWindowDimensions();
  return <Modal transparent visible animationType="fade" onRequestClose={onClose}>
    <View style={styles.overlay}>
      <Pressable accessibilityLabel="Close about" onPress={onClose} style={[StyleSheet.absoluteFill, styles.backdrop]} />
      <View role="dialog" aria-modal aria-label="About Lumière" testID="about" style={[styles.card, { width: Math.min(320, window.width - 48) }]}>
        <Image accessibilityLabel="TMDB logo" source={require('./assets/tmdb-logo.svg')} resizeMode="contain" style={styles.logo} />
        <Text style={styles.notice}>This product uses the TMDB API but is not endorsed or certified by TMDB.</Text>
      </View>
    </View>
  </Modal>;
}

// Overlay, backdrop and card match MovieDetailsModal's.
const createStyles = (colors: ThemeColors) => StyleSheet.create({
  overlay: { flex: 1, alignItems: 'center', justifyContent: 'center' },
  backdrop: { backgroundColor: 'rgba(20, 17, 15, 0.3)' },
  card: { borderRadius: 6, overflow: 'hidden', backgroundColor: colors.background, boxShadow: '0 24px 70px rgba(0, 0, 0, 0.35)', padding: 24, gap: 16 },
  logo: { width: LOGO_WIDTH, height: LOGO_HEIGHT },
  notice: { ...type.hint, color: colors.muted },
});

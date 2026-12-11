import { useState } from 'react';
import { Image, StyleSheet, View } from 'react-native';
import { useThemedStyles, type ThemeColors } from './theme';

const BASE = 58;

/** A round profile photo, or the silhouette placeholder when there is none or it fails. */
export function PersonAvatar({ name, imageUrl, size = BASE }: { name: string; imageUrl: string | null; size?: number }) {
  const styles = useThemedStyles(createStyles);
  const [failedUrl, setFailedUrl] = useState<string | null>(null);
  const scale = (value: number) => Math.round(value * size / BASE);
  const circle = { width: size, height: size, borderRadius: size / 2 };
  if (imageUrl && imageUrl !== failedUrl) {
    return <Image accessibilityLabel={name + ' profile'} source={{ uri: imageUrl }} style={circle} onError={() => setFailedUrl(imageUrl)} />;
  }
  return <View accessibilityRole="image" accessibilityLabel={name + ' silhouette'} style={[styles.silhouette, circle]}>
    <View style={[styles.part, { width: scale(19), height: scale(19), borderRadius: scale(10), marginTop: scale(10) }]} />
    <View style={[styles.part, { width: scale(43), height: scale(32), borderRadius: scale(22), marginTop: scale(4) }]} />
  </View>;
}

const createStyles = (colors: ThemeColors) => StyleSheet.create({
  silhouette: { overflow: 'hidden', backgroundColor: colors.surface, alignItems: 'center', borderWidth: 1, borderColor: colors.avatarBorder },
  part: { backgroundColor: colors.silhouette },
});

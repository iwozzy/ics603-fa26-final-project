import { useEffect, useRef, useState } from 'react';
import { Image, StyleSheet, View } from 'react-native';
import { useThemedStyles, type ThemeColors } from './theme';

const BASE = 58;

/**
 * A round profile photo, or the silhouette placeholder when there is none or it fails.
 * `onSettled` is called once per photo when it loads or fails, and once for a silhouette.
 */
export function PersonAvatar({ name, imageUrl, size = BASE, onSettled }: { name: string; imageUrl: string | null; size?: number; onSettled?: () => void }) {
  const styles = useThemedStyles(createStyles);
  const [failedUrl, setFailedUrl] = useState<string | null>(null);
  // The photo (or null, for no photo) onSettled was last called for.
  const settledFor = useRef<string | null | undefined>(undefined);
  const settle = (key: string | null) => {
    if (settledFor.current === key) return;
    settledFor.current = key;
    onSettled?.();
  };
  useEffect(() => {
    if (imageUrl || settledFor.current === null) return;
    settledFor.current = null;
    onSettled?.();
  }, [imageUrl, onSettled]);
  const scale = (value: number) => Math.round(value * size / BASE);
  const circle = { width: size, height: size, borderRadius: size / 2 };
  if (imageUrl && imageUrl !== failedUrl) {
    return <Image accessibilityLabel={name + ' profile'} source={{ uri: imageUrl }} style={[circle, styles.photo]}
      onLoad={() => { settle(imageUrl); }} onError={() => { settle(imageUrl); setFailedUrl(imageUrl); }} />;
  }
  return <View accessibilityRole="image" accessibilityLabel={name + ' silhouette'} style={[styles.silhouette, circle]}>
    <View style={[styles.part, { width: scale(19), height: scale(19), borderRadius: scale(10), marginTop: scale(10) }]} />
    <View style={[styles.part, { width: scale(43), height: scale(32), borderRadius: scale(22), marginTop: scale(4) }]} />
  </View>;
}

const createStyles = (colors: ThemeColors) => StyleSheet.create({
  silhouette: { overflow: 'hidden', backgroundColor: colors.surface, alignItems: 'center', borderWidth: 1, borderColor: colors.avatarBorder },
  part: { backgroundColor: colors.silhouette },
  // Full colour: never tinted or filtered.
  photo: { borderWidth: 1, borderColor: colors.avatarBorder },
});

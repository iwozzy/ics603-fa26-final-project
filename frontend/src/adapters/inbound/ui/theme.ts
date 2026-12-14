import { useMemo } from 'react';
import { useColorScheme } from 'react-native';

// Warm paper and warm black, with one gold accent. Gold marks only selection,
// the logo's accent, the check in done states and keyboard focus.
export const light = {
  background: '#faf7f1',
  surface: '#f1ece3',
  text: '#1e1a16',
  heading: '#1e1a16',
  body: '#3f3933',
  secondary: '#5e564d',
  muted: '#6f665c',
  hint: '#6f665c',
  // Empty-list placeholders: fainter than hint.
  emptyHint: '#cdc4b8',
  placeholder: '#958b80',
  border: '#d9d0c3',
  divider: '#e6dfd4',
  avatarBorder: '#d9d0c3',
  silhouette: '#a39a8f',
  accent: '#a97b26',
  focus: '#a97b26',
  button: '#ece5da',
  icon: '#6f665c',
  spinner: '#6f665c',
};

export type ThemeColors = typeof light;

/** Rows draw a 1px divider below themselves, counted in fixed row heights. */
export const DIVIDER_WIDTH = 1;

export const dark: ThemeColors = {
  background: '#131110',
  surface: '#1f1c19',
  text: '#f3eee6',
  heading: '#f3eee6',
  body: '#d3ccc2',
  secondary: '#b5ada2',
  muted: '#968d82',
  hint: '#968d82',
  emptyHint: '#4a443e',
  placeholder: '#7d7469',
  border: '#3d3833',
  divider: '#2c2825',
  avatarBorder: '#3d3833',
  silhouette: '#7d7469',
  accent: '#dcb062',
  focus: '#dcb062',
  button: '#2c2825',
  icon: '#b5ada2',
  spinner: '#b5ada2',
};

export function useTheme(): ThemeColors {
  return useColorScheme() === 'dark' ? dark : light;
}

export function useThemedStyles<T>(createStyles: (colors: ThemeColors) => T): T {
  const colors = useTheme();
  return useMemo(() => createStyles(colors), [colors, createStyles]);
}

function channels(hex: string): number[] {
  const digits = hex.replace('#', '');
  const full = digits.length === 3 ? [...digits].map(digit => digit + digit).join('') : digits;
  return [0, 2, 4].map(start => parseInt(full.slice(start, start + 2), 16));
}

function relativeLuminance(hex: string): number {
  const [r, g, b] = channels(hex).map(channel => {
    const value = channel / 255;
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/** WCAG contrast ratio between two hex colours, from 1 to 21. */
export function contrastRatio(foreground: string, background: string): number {
  const [lighter, darker] = [relativeLuminance(foreground), relativeLuminance(background)].sort((a, b) => b - a);
  return (lighter + 0.05) / (darker + 0.05);
}

/** A hex colour at zero alpha: fading from it changes only opacity, never the hue. */
export function clearOf(hex: string): string {
  const [r, g, b] = channels(hex);
  return `rgba(${r}, ${g}, ${b}, 0)`;
}

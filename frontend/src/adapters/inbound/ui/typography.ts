import { InstrumentSerif_400Regular, InstrumentSerif_400Regular_Italic } from '@expo-google-fonts/instrument-serif';
import { Inter_400Regular, Inter_500Medium, Inter_600SemiBold } from '@expo-google-fonts/inter';
import type { TextStyle } from 'react-native';

// Each weight is its own family, because native platforms resolve weights by
// family name. Never pair these with fontWeight.
export const fonts = {
  serif: 'InstrumentSerif_400Regular',
  serifItalic: 'InstrumentSerif_400Regular_Italic',
  sans: 'Inter_400Regular',
  sansMedium: 'Inter_500Medium',
  sansSemiBold: 'Inter_600SemiBold',
} as const;

export const fontSources = {
  [fonts.serif]: InstrumentSerif_400Regular,
  [fonts.serifItalic]: InstrumentSerif_400Regular_Italic,
  [fonts.sans]: Inter_400Regular,
  [fonts.sansMedium]: Inter_500Medium,
  [fonts.sansSemiBold]: Inter_600SemiBold,
};

const scale = {
  logo: { fontFamily: fonts.serifItalic, fontSize: 42, lineHeight: 52 },
  logoNarrow: { fontFamily: fonts.serifItalic, fontSize: 28, lineHeight: 35 },
  navLink: { fontFamily: fonts.sans, fontSize: 15 },
  navLinkNarrow: { fontFamily: fonts.sans, fontSize: 14 },
  navLinkCurrent: { fontFamily: fonts.sansMedium },
  tabLarge: { fontFamily: fonts.serif, fontSize: 36 },
  tabLargeNarrow: { fontFamily: fonts.serif, fontSize: 27 },
  tabCompact: { fontFamily: fonts.sans, fontSize: 12, textTransform: 'uppercase', letterSpacing: 2.2 },
  tabCompactSelected: { fontFamily: fonts.sansMedium },
  rowTitle: { fontFamily: fonts.serif, fontSize: 26, lineHeight: 29 },
  rowMeta: { fontFamily: fonts.sans, fontSize: 13, lineHeight: 19 },
  timelineTitle: { fontFamily: fonts.serif, fontSize: 34, lineHeight: 37 },
  timelineTitleNarrow: { fontFamily: fonts.serif, fontSize: 25, lineHeight: 28 },
  timelineDate: { fontFamily: fonts.sans, fontSize: 12, textTransform: 'uppercase', letterSpacing: 1.7 },
  timelineOverview: { fontFamily: fonts.sans, fontSize: 15, lineHeight: 25 },
  creditName: { fontFamily: fonts.serif, fontSize: 21, lineHeight: 24 },
  creditRoles: { fontFamily: fonts.sans, fontSize: 14, lineHeight: 20 },
  pill: { fontFamily: fonts.sansMedium, fontSize: 13 },
  input: { fontFamily: fonts.sans, fontSize: 17 },
  hint: { fontFamily: fonts.sans, fontSize: 15, lineHeight: 23 },
} satisfies Record<string, TextStyle>;

export const type: Record<keyof typeof scale, TextStyle> = scale;

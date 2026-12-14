import { Text, View } from 'react-native';
import { useTheme } from './theme';
import { type } from './typography';

// The box around the grave accent of "è", in fractions of the font size,
// measured from the start of the word and the top of the line box. It must
// hold the accent and none of the e's bowl or the i's dot.
const ACCENT = { left: 2.02, top: 0, width: 0.38, height: 0.4 };
// Wide enough that the clipped copy never wraps inside its narrow box.
const WORD_WIDTH = 6;

/**
 * "Lumière" in the italic serif with only the accent in gold: a gold copy of
 * the word is stacked on the ink one and clipped to the accent. Both copies
 * use the same bundled font, so they line up on every platform. Only the ink
 * copy is exposed to assistive technology.
 */
export function Logo({ narrow }: { narrow: boolean }) {
  const colors = useTheme();
  const style = narrow ? type.logoNarrow : type.logo;
  const em = style.fontSize as number;
  return <View testID="logo" style={{ alignSelf: 'flex-start' }}>
    {/* A wordmark: pinned against the OS text size, which would scale the glyphs but not the clip box. */}
    <Text allowFontScaling={false} style={[style, { color: colors.text }]}>Lumière</Text>
    <View testID="logo-accent" aria-hidden accessibilityElementsHidden importantForAccessibility="no-hide-descendants"
      style={{ position: 'absolute', overflow: 'hidden', pointerEvents: 'none', left: ACCENT.left * em, top: ACCENT.top * em, width: ACCENT.width * em, height: ACCENT.height * em }}>
      {/* A View, not the Text, carries the width: the web caps a one-line Text at its parent's width. */}
      <View style={{ position: 'absolute', left: -ACCENT.left * em, top: -ACCENT.top * em, width: WORD_WIDTH * em }}>
        <Text allowFontScaling={false} style={[style, { color: colors.accent, userSelect: 'none' }]}>Lumière</Text>
      </View>
    </View>
  </View>;
}

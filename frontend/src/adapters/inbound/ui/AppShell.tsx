import { useState, type PropsWithChildren } from 'react';
import { Link, usePathname } from 'expo-router';
import { Pressable, StyleSheet, View } from 'react-native';
import { AboutModal } from './AboutModal';
import { useNarrowLayout } from './layout';
import { keyboardFocus } from './keyboardFocus';
import { Logo } from './Logo';
import { SelectionMark } from './SelectionMark';
import { useThemedStyles, type ThemeColors } from './theme';
import { type } from './typography';
export function AppShell({ children }: PropsWithChildren) {
  const styles = useThemedStyles(createStyles);
  const pathname = usePathname();
  const narrow = useNarrowLayout();
  const [focused, setFocused] = useState<string | null>(null);
  const [about, setAbout] = useState(false);
  return <View style={[styles.shell, narrow && styles.narrow]}>
    <View style={[styles.sidebar, narrow && styles.topbar]}>
      <View style={!narrow && styles.brand}>
        {/* react-native-web's Pressable ignores focusable and forces a pointer cursor, so tabIndex and cursor are set too. */}
        <Pressable accessibilityRole="button" accessibilityLabel="About Lumière" focusable={false} tabIndex={-1} onPress={() => setAbout(true)} style={styles.wordmark}>
          <Logo narrow={narrow} />
        </Pressable>
      </View>
      <View role="navigation" accessibilityLabel="Main navigation" style={[styles.links, narrow && styles.horizontal]}>
        {([{ href: '/', label: 'Search' }, { href: '/timeline', label: 'Timeline' }, { href: '/following', label: 'Following' }, { href: '/watchlist', label: 'Watchlist' }] as const).map(({ href, label }) => {
          const current = pathname === href;
          // Link takes no focus handlers; its focus events bubble to this wrapper.
          return <View key={href} testID={`nav-${label}`} style={styles.item}
            onFocus={() => setFocused(keyboardFocus() ? href : null)} onBlur={() => setFocused(previous => previous === href ? null : previous)}>
            <Link href={href} aria-current={current ? 'page' : undefined}
              style={[styles.link, narrow && styles.compactLink, current && styles.current, focused === href && styles.focused]}>{label}</Link>
            {current && <SelectionMark width={12} placement={narrow ? 'below' : 'left'} />}
          </View>;
        })}
      </View>
    </View>
    <View style={styles.content}>{children}</View>
    {about && <AboutModal onClose={() => setAbout(false)} />}
  </View>;
}
const createStyles = (colors: ThemeColors) => StyleSheet.create({
  shell: { flex: 1, flexDirection: 'row', backgroundColor: colors.background }, narrow: { flexDirection: 'column' },
  sidebar: { width: 220, borderRightWidth: 1, borderColor: colors.divider, padding: 20, paddingTop: 36 },
  // Below ~370px the links wrap beneath the brand instead of scrolling the page sideways.
  topbar: { width: '100%', padding: 12, paddingTop: 16, borderRightWidth: 0, borderBottomWidth: 1, flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', rowGap: 8 },
  brand: { marginBottom: 56 },
  // Looks and focuses exactly like the plain wordmark; the press area is only the word.
  wordmark: { alignSelf: 'flex-start', cursor: 'auto', outlineWidth: 0 },
  links: { gap: 8 }, horizontal: { flexDirection: 'row', gap: 2 },
  item: { position: 'relative' },
  // The left padding leaves room for the 12px selection dash.
  link: { ...type.navLink, minHeight: 44, lineHeight: 20, borderRadius: 2, outlineStyle: 'solid', outlineWidth: 0, paddingVertical: 12, paddingRight: 12, paddingLeft: 24, color: colors.muted }, current: { ...type.navLinkCurrent, color: colors.text },
  // The browser's ring is replaced by a gold one, on keyboard focus only.
  focused: { outlineWidth: 2, outlineColor: colors.focus },
  // Four destinations must fit a 375px top bar beside the brand.
  compactLink: { ...type.navLinkNarrow, paddingLeft: 4, paddingRight: 4 },
  content: { flex: 1, minWidth: 0, minHeight: 0 },
});

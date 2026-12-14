import type { PropsWithChildren } from 'react';
import { Link, usePathname } from 'expo-router';
import { StyleSheet, View } from 'react-native';
import { useNarrowLayout } from './layout';
import { Logo } from './Logo';
import { SelectionMark } from './SelectionMark';
import { useThemedStyles, type ThemeColors } from './theme';
import { type } from './typography';
export function AppShell({ children }: PropsWithChildren) {
  const styles = useThemedStyles(createStyles);
  const pathname = usePathname();
  const narrow = useNarrowLayout();
  return <View style={[styles.shell, narrow && styles.narrow]}>
    <View style={[styles.sidebar, narrow && styles.topbar]}>
      <View style={!narrow && styles.brand}><Logo narrow={narrow} /></View>
      <View role="navigation" accessibilityLabel="Main navigation" style={[styles.links, narrow && styles.horizontal]}>
        {([{ href: '/', label: 'Search' }, { href: '/timeline', label: 'Timeline' }, { href: '/following', label: 'Following' }, { href: '/watchlist', label: 'Watchlist' }] as const).map(({ href, label }) => {
          const current = pathname === href;
          return <View key={href} testID={`nav-${label}`} style={styles.item}>
            <Link href={href} aria-current={current ? 'page' : undefined} style={[styles.link, narrow && styles.compactLink, current && styles.current]}>{label}</Link>
            {current && <SelectionMark width={12} placement={narrow ? 'below' : 'left'} />}
          </View>;
        })}
      </View>
    </View>
    <View style={styles.content}>{children}</View>
  </View>;
}
const createStyles = (colors: ThemeColors) => StyleSheet.create({
  shell: { flex: 1, flexDirection: 'row', backgroundColor: colors.background }, narrow: { flexDirection: 'column' },
  sidebar: { width: 220, borderRightWidth: 1, borderColor: colors.divider, padding: 20, paddingTop: 36 },
  // Below ~370px the links wrap beneath the brand instead of scrolling the page sideways.
  topbar: { width: '100%', padding: 12, paddingTop: 16, borderRightWidth: 0, borderBottomWidth: 1, flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', rowGap: 8 },
  brand: { marginBottom: 56 },
  links: { gap: 8 }, horizontal: { flexDirection: 'row', gap: 2 },
  item: { position: 'relative' },
  // The left padding leaves room for the 12px selection dash.
  link: { ...type.navLink, minHeight: 44, lineHeight: 20, paddingVertical: 12, paddingRight: 12, paddingLeft: 24, color: colors.muted }, current: { ...type.navLinkCurrent, color: colors.text },
  // Four destinations must fit a 375px top bar beside the brand.
  compactLink: { ...type.navLinkNarrow, paddingHorizontal: 4, paddingVertical: 12 },
  content: { flex: 1, minWidth: 0, minHeight: 0 },
});

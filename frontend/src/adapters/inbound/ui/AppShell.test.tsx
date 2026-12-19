import { fireEvent, render, screen, within } from '@testing-library/react-native';
import { StyleSheet, Text } from 'react-native';
import { AppShell } from './AppShell';
import { light } from './theme';
import { fonts } from './typography';
let mockNarrow = false;
jest.mock('./layout', () => ({ ...jest.requireActual('./layout'), useNarrowLayout: () => mockNarrow }));
beforeEach(() => { mockNarrow = false; });
jest.mock('expo-router', () => ({
  usePathname: () => '/timeline',
  Link: ({ children, href, ...props }: { children: React.ReactNode; href: string }) => {
    const { Text } = jest.requireActual<typeof import('react-native')>('react-native');
    return <Text {...props} accessibilityRole="link" {...{ href }}>{children}</Text>;
  },
}));
test('shell always renders four navigation destinations in order and highlights current route', async () => {
  await render(<AppShell><Text>Content</Text></AppShell>);
  expect(screen.getByText('Lumière')).toBeTruthy();
  expect(screen.getByRole('link', { name: 'Search' }).props.href).toBe('/');
  expect(screen.getByRole('link', { name: 'Following' }).props.href).toBe('/following');
  expect(screen.getByRole('link', { name: 'Watchlist' }).props.href).toBe('/watchlist');
  expect(screen.getAllByRole('link').map(link => link.props.href)).toEqual(['/', '/timeline', '/following', '/watchlist']);
  expect(screen.getByRole('link', { name: 'Timeline' }).props['aria-current']).toBe('page');
  expect(screen.getByRole('link', { name: 'Following' }).props['aria-current']).toBeUndefined();
  expect(screen.getByRole('link', { name: 'Watchlist' }).props['aria-current']).toBeUndefined();
  expect(screen.getByText('Content')).toBeTruthy();
});

const mark = (label: string) => within(screen.getByTestId(`nav-${label}`)).queryByTestId('selection-mark', { includeHiddenElements: true });
test.each([[false, { left: 0, width: 12 }], [true, { bottom: 0, width: 12 }]])('only the current link carries the gold mark, in medium ink (narrow: %s)', async (narrow, placement) => {
  mockNarrow = narrow;
  await render(<AppShell><Text>Content</Text></AppShell>);
  expect(StyleSheet.flatten(mark('Timeline')!.props.style)).toMatchObject(placement);
  const current = StyleSheet.flatten(screen.getByRole('link', { name: 'Timeline' }).props.style);
  expect(current).toMatchObject({ fontFamily: fonts.sansMedium, color: light.text });
  expect(current.backgroundColor).toBeUndefined();
  expect(current.fontWeight).toBeUndefined();
  for (const label of ['Search', 'Following', 'Watchlist']) {
    expect(mark(label)).toBeNull();
    expect(StyleSheet.flatten(screen.getByRole('link', { name: label }).props.style)).toMatchObject({ fontFamily: fonts.sans, color: light.muted });
  }
});
test('the brand is the gold-accent logo, read once', async () => {
  await render(<AppShell><Text>Content</Text></AppShell>);
  expect(screen.getAllByText('Lumière')).toHaveLength(1);
  expect(screen.getByTestId('logo-accent', { includeHiddenElements: true })).toBeTruthy();
});
test.each([false, true])('every link keeps a 44px hit area (narrow: %s)', async narrow => {
  mockNarrow = narrow;
  await render(<AppShell><Text>Content</Text></AppShell>);
  for (const link of screen.getAllByRole('link')) expect(StyleSheet.flatten(link.props.style).minHeight).toBeGreaterThanOrEqual(44);
});
test('narrow links drop the room for the side dash, so four fit beside the logo', async () => {
  mockNarrow = true;
  await render(<AppShell><Text>Content</Text></AppShell>);
  for (const link of screen.getAllByRole('link')) expect(StyleSheet.flatten(link.props.style)).toMatchObject({ paddingLeft: 4, paddingRight: 4 });
});
test('a keyboard-focused link shows a gold outline instead of the browser ring', async () => {
  await render(<AppShell><Text>Content</Text></AppShell>);
  const link = () => StyleSheet.flatten(screen.getByRole('link', { name: 'Following' }).props.style);
  expect(link()).toMatchObject({ outlineStyle: 'solid', outlineWidth: 0 });
  await fireEvent(screen.getByRole('link', { name: 'Following' }), 'focus');
  expect(link()).toMatchObject({ outlineStyle: 'solid', outlineWidth: 2, outlineColor: light.focus });
  await fireEvent(screen.getByRole('link', { name: 'Following' }), 'blur');
  expect(link()).toMatchObject({ outlineWidth: 0 });
});

const wordmark = () => screen.getByRole('button', { name: 'About Lumière' });

test.each([false, true])('pressing the wordmark opens About; the backdrop closes it; it reopens (narrow: %s)', async narrow => {
  mockNarrow = narrow;
  await render(<AppShell><Text>Content</Text></AppShell>);
  expect(screen.queryByTestId('about')).toBeNull();
  await fireEvent.press(wordmark());
  expect(screen.getByTestId('about')).toBeTruthy();
  await fireEvent.press(screen.getByLabelText('Close about', { includeHiddenElements: true }));
  expect(screen.queryByTestId('about')).toBeNull();
  await fireEvent.press(wordmark());
  expect(screen.getByTestId('about')).toBeTruthy();
});

test('the wordmark is never a tab stop and looks exactly like the plain logo', async () => {
  await render(<AppShell><Text>Content</Text></AppShell>);
  expect(wordmark().props.tabIndex).toBe(-1);
  expect(wordmark().props.focusable).toBe(false);
  expect(StyleSheet.flatten(wordmark().props.style)).toEqual({ alignSelf: 'flex-start', cursor: 'auto', outlineWidth: 0 });
  await fireEvent(wordmark(), 'focus');
  expect(StyleSheet.flatten(wordmark().props.style)).toEqual({ alignSelf: 'flex-start', cursor: 'auto', outlineWidth: 0 });
});

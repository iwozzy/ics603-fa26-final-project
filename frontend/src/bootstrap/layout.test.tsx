import { render, screen } from '@testing-library/react-native';
import { StyleSheet } from 'react-native';
import { useFonts } from 'expo-font';
import Layout from '../app/_layout';
import { light } from '../adapters/inbound/ui/theme';

jest.mock('expo-font', () => ({ useFonts: jest.fn() }));
jest.mock('expo-status-bar', () => ({ StatusBar: () => null }));
jest.mock('expo-router', () => {
  function Stack({ children }: { children?: React.ReactNode }) { return <>{children}</>; }
  Stack.Screen = function Screen() { return null; };
  return { Stack };
});
jest.mock('./Providers', () => ({ Providers: ({ children }: { children: React.ReactNode }) => <>{children}</> }));
jest.mock('../adapters/inbound/ui/AppShell', () => ({
  AppShell: ({ children }: { children: React.ReactNode }) => {
    const { View } = jest.requireActual<typeof import('react-native')>('react-native');
    return <View testID="app-shell">{children}</View>;
  },
}));

const mockedUseFonts = useFonts as jest.MockedFunction<typeof useFonts>;

test('while fonts load, only the warm background is painted', async () => {
  mockedUseFonts.mockReturnValue([false, null]);
  await render(<Layout />);
  expect(StyleSheet.flatten(screen.getByTestId('font-gate').props.style)).toMatchObject({ flex: 1, backgroundColor: light.background });
  expect(screen.queryByTestId('app-shell')).toBeNull();
});

test('once fonts load, the app renders', async () => {
  mockedUseFonts.mockReturnValue([true, null]);
  await render(<Layout />);
  expect(screen.getByTestId('app-shell')).toBeTruthy();
  expect(screen.queryByTestId('font-gate')).toBeNull();
});

test('a font load error still renders the app, in system fonts', async () => {
  mockedUseFonts.mockReturnValue([false, new Error('x')]);
  await render(<Layout />);
  expect(screen.getByTestId('app-shell')).toBeTruthy();
});

import { useFonts } from 'expo-font';
import { Stack } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { View } from 'react-native';
import { AppShell } from '../adapters/inbound/ui/AppShell';
import { useTheme } from '../adapters/inbound/ui/theme';
import { fontSources } from '../adapters/inbound/ui/typography';
import { Providers } from '../bootstrap/Providers';
export default function Layout() {
  const colors = useTheme();
  const [loaded, error] = useFonts(fontSources);
  // Paint only the background until the bundled fonts are ready, so text never
  // jumps from system fonts. A load error falls back to system fonts.
  if (!loaded && !error) return <View testID="font-gate" style={{ flex: 1, backgroundColor: colors.background }} />;
  return <Providers><AppShell>
    <StatusBar style="auto" />
    <Stack screenOptions={{ headerShown: false, title: 'Lumiere', contentStyle: { backgroundColor: colors.background } }}>
      <Stack.Screen name="index" dangerouslySingular />
      <Stack.Screen name="timeline" dangerouslySingular />
      <Stack.Screen name="following" dangerouslySingular />
      <Stack.Screen name="watchlist" dangerouslySingular />
    </Stack>
  </AppShell></Providers>;
}

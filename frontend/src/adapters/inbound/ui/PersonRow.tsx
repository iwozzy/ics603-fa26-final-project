import type { ReactNode } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import type { PersonSummary } from '../../../domain/people';
import { PersonAvatar } from './PersonAvatar';
import { useThemedStyles, type ThemeColors } from './theme';

export function PersonRow({ person, action }: { person: PersonSummary; action?: ReactNode }) {
  const styles = useThemedStyles(createStyles);
  const metadata = [person.knownForDepartment?.trim(), person.knownFor.filter(title => title.trim()).slice(0, 3).join(', ')].filter(Boolean).join(' · ');
  return <View style={styles.row}>
    <PersonAvatar name={person.name} imageUrl={person.profileImageUrl} />
    <View style={styles.details}><Text style={styles.name}>{person.name}</Text>{metadata ? <Text style={styles.metadata}>{metadata}</Text> : null}</View>
    {action}
  </View>;
}
const createStyles = (colors: ThemeColors) => StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', gap: 16, paddingVertical: 14 },
  details: { flex: 1, minWidth: 0, gap: 6 }, name: { fontSize: 21, fontWeight: '600', color: colors.text }, metadata: { fontSize: 15, color: colors.muted, lineHeight: 22 },
});

import { StyleSheet, Text, View } from 'react-native';
import type { CreditPerson } from '../../../domain/movie-details';
import { PersonAvatar } from './PersonAvatar';
import { useThemedStyles, type ThemeColors } from './theme';

export function CreditRow({ person }: { person: CreditPerson }) {
  const styles = useThemedStyles(createStyles);
  return <View testID={'credit-row-' + person.id} style={styles.row}>
    <PersonAvatar name={person.name} imageUrl={person.profileImageUrl} size={48} />
    <View style={styles.details}>
      <Text style={styles.name}>{person.name}</Text>
      {person.roles.length ? <Text style={styles.roles}>{person.roles.join(' · ')}</Text> : null}
    </View>
  </View>;
}

const createStyles = (colors: ThemeColors) => StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', gap: 14, paddingVertical: 10 },
  details: { flex: 1, minWidth: 0, gap: 4 },
  name: { fontSize: 17, fontWeight: '600', color: colors.text },
  roles: { fontSize: 14, lineHeight: 20, color: colors.muted },
});

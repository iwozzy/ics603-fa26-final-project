import { StyleSheet, Text, View } from 'react-native';
import type { CreditPerson } from '../../../domain/movie-details';
import { PersonAvatar } from './PersonAvatar';
import { useThemedStyles, type ThemeColors } from './theme';

const AVATAR_SIZE = 64;
const ROW_PADDING = 10;
/** A row's height: its avatar is taller than the name and one line of roles. */
export const CREDIT_ROW_HEIGHT = AVATAR_SIZE + 2 * ROW_PADDING;

export function CreditRow({ person, testID, onSettled }: { person: CreditPerson; testID?: string; onSettled?: () => void }) {
  const styles = useThemedStyles(createStyles);
  return <View testID={testID ?? 'credit-row-' + person.key} style={styles.row}>
    <PersonAvatar name={person.name} imageUrl={person.profileImageUrl} size={AVATAR_SIZE} onSettled={onSettled} />
    <View style={styles.details}>
      <Text style={styles.name}>{person.name}</Text>
      {person.roles.length ? <Text style={styles.roles}>{person.roles.join(' · ')}</Text> : null}
    </View>
  </View>;
}

const createStyles = (colors: ThemeColors) => StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', gap: 14, paddingVertical: ROW_PADDING },
  details: { flex: 1, minWidth: 0, gap: 4 },
  name: { fontSize: 17, fontWeight: '600', color: colors.text },
  roles: { fontSize: 14, lineHeight: 20, color: colors.muted },
});

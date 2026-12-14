import { StyleSheet, Text, View } from 'react-native';
import type { CreditPerson } from '../../../domain/movie-details';
import { PersonAvatar } from './PersonAvatar';
import { DIVIDER_WIDTH, useThemedStyles, type ThemeColors } from './theme';
import { type } from './typography';

const AVATAR_SIZE = 64;
const ROW_PADDING = 10;
/** A row's height: its avatar is taller than the name and one line of roles, plus its divider. */
export const CREDIT_ROW_HEIGHT = AVATAR_SIZE + 2 * ROW_PADDING + DIVIDER_WIDTH;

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
  row: { flexDirection: 'row', alignItems: 'center', gap: 14, paddingVertical: ROW_PADDING, borderBottomWidth: DIVIDER_WIDTH, borderBottomColor: colors.divider },
  details: { flex: 1, minWidth: 0, gap: 2 },
  name: { ...type.creditName, color: colors.text },
  roles: { ...type.creditRoles, color: colors.muted },
});

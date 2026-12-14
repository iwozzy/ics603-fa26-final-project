import { Pressable, Text, type TextStyle } from 'react-native';

/**
 * An example search that is secretly tappable: it looks exactly like plain hint text, with no
 * pointer cursor or hover style, and stays out of the tab order. The field remains the main path.
 */
export function ExampleSearch({ label, onPress, style }: { label: string; onPress(): void; style: TextStyle }) {
  // RN Web's Pressable ignores `focusable` for tab order, so tabIndex keeps it out; Text onPress would force a pointer cursor.
  return <Pressable tabIndex={-1} accessible={false} onPress={onPress} style={{ alignSelf: 'flex-start', cursor: 'auto' }}>
    <Text style={style}>{label}</Text>
  </Pressable>;
}

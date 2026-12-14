import { View, type ViewStyle } from 'react-native';
import { useTheme } from './theme';

type Props = { width: 12 | 16 | 22; placement: 'below' | 'left' };

/**
 * The short gold line that marks what is selected. It is absolutely
 * positioned: the parent sets the distance with its own padding.
 */
export function SelectionMark({ width, placement }: Props) {
  const colors = useTheme();
  const position: ViewStyle = placement === 'below'
    ? { bottom: 0, left: '50%', marginLeft: -width / 2 }
    : { left: 0, top: '50%', marginTop: -1 };
  return <View testID="selection-mark" aria-hidden accessibilityElementsHidden importantForAccessibility="no-hide-descendants"
    style={[{ position: 'absolute', width, height: 2, borderRadius: 1, backgroundColor: colors.accent, pointerEvents: 'none' }, position]} />;
}

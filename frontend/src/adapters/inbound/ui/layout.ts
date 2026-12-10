import { useWindowDimensions } from 'react-native';

/** Below this window width the sidebar becomes a top bar and screens compact their chrome. */
export const NARROW_LAYOUT_WIDTH = 600;

export function useNarrowLayout() {
  return useWindowDimensions().width < NARROW_LAYOUT_WIDTH;
}

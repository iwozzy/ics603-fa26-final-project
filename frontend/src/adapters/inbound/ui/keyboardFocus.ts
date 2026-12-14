import { Platform } from 'react-native';

/** Whether the element just focused should show a focus ring: always on native, :focus-visible on the web. */
export function keyboardFocus(): boolean {
  if (Platform.OS !== 'web' || typeof document === 'undefined') return true;
  return document.activeElement?.matches(':focus-visible') === true;
}

import { Platform } from 'react-native';
import { keyboardFocus } from './keyboardFocus';

afterEach(() => { jest.restoreAllMocks(); delete (globalThis as { document?: unknown }).document; });

test('native focus always comes from a keyboard or assistive technology', () => {
  expect(keyboardFocus()).toBe(true);
});

test.each([[true, true], [false, false]])('on the web it follows :focus-visible (%s)', (visible, expected) => {
  jest.replaceProperty(Platform, 'OS', 'web');
  (globalThis as { document?: unknown }).document = { activeElement: { matches: (selector: string) => selector === ':focus-visible' && visible } };
  expect(keyboardFocus()).toBe(expected);
});

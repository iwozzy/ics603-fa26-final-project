import type { TextStyle } from 'react-native';
import { fonts, fontSources, type } from './typography';

const families: string[] = Object.values(fonts);

test('every type style uses a bundled family and never a separate weight', () => {
  for (const [name, style] of Object.entries(type) as [string, TextStyle][]) {
    expect([name, families.includes(style.fontFamily as string)]).toEqual([name, true]);
    expect([name, style.fontWeight]).toEqual([name, undefined]);
  }
});

test('every family is bundled under its own name', () => {
  expect(Object.keys(fontSources).sort()).toEqual([...families].sort());
});

test('the scale follows the spec', () => {
  expect(type.logo).toEqual({ fontFamily: fonts.serifItalic, fontSize: 42, lineHeight: 52 });
  expect(type.tabLarge).toEqual({ fontFamily: fonts.serif, fontSize: 36 });
  expect(type.tabCompact).toEqual({ fontFamily: fonts.sans, fontSize: 12, textTransform: 'uppercase', letterSpacing: 2.2 });
  expect(type.rowTitle).toEqual({ fontFamily: fonts.serif, fontSize: 26, lineHeight: 29 });
  expect(type.pill).toEqual({ fontFamily: fonts.sansMedium, fontSize: 13 });
});

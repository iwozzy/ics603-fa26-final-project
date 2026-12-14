import { clearOf, contrastRatio, dark, light, type ThemeColors } from './theme';

describe('clearOf', () => {
  test('keeps a hex colour\'s channels at zero alpha, so a fade from it never passes through grey', () => {
    expect(clearOf('#ffffff')).toBe('rgba(255, 255, 255, 0)');
    expect(clearOf('#4279b2')).toBe('rgba(66, 121, 178, 0)');
    expect(clearOf('#FFF')).toBe('rgba(255, 255, 255, 0)');
  });
});

describe('contrastRatio', () => {
  test('follows WCAG relative luminance', () => {
    expect(contrastRatio('#000000', '#ffffff')).toBeCloseTo(21, 5);
    expect(contrastRatio('#a97b26', '#f7f7f8')).toBeCloseTo(3.54, 1);
  });

  test('is symmetric', () => {
    expect(contrastRatio('#f7f7f8', '#a97b26')).toBeCloseTo(contrastRatio('#a97b26', '#f7f7f8'), 10);
  });
});

const textRoles = ['text', 'heading', 'body', 'secondary', 'muted', 'hint', 'icon'] as const;

describe.each([['light', light], ['dark', dark]] as [string, ThemeColors][])('%s palette', (_name, colors) => {
  describe.each(['background', 'surface'] as const)('on %s', ground => {
    test.each(textRoles)('%s text reaches 4.5:1', role => {
      expect(contrastRatio(colors[role], colors[ground])).toBeGreaterThanOrEqual(4.5);
    });

    test('the gold accent reaches 3:1', () => {
      expect(contrastRatio(colors.accent, colors[ground])).toBeGreaterThanOrEqual(3);
    });

    test('the placeholder stays legible at 2.8:1', () => {
      expect(contrastRatio(colors.placeholder, colors[ground])).toBeGreaterThanOrEqual(2.8);
    });
  });

  test('focus is the gold accent', () => {
    expect(colors.focus).toBe(colors.accent);
  });
});

test('cool neutral paper and warm black, with brass and champagne gold', () => {
  expect(light.background).toBe('#f7f7f8');
  expect(light.surface).toBe('#ecedee');
  expect(light.text).toBe('#1a1b1b');
  expect(dark.background).toBe('#131110');
  expect(light.accent).toBe('#a97b26');
  expect(dark.accent).toBe('#dcb062');
});

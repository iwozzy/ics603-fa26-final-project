import { clearOf } from './theme';

describe('clearOf', () => {
  test('keeps a hex colour\'s channels at zero alpha, so a fade from it never passes through grey', () => {
    expect(clearOf('#ffffff')).toBe('rgba(255, 255, 255, 0)');
    expect(clearOf('#4279b2')).toBe('rgba(66, 121, 178, 0)');
    expect(clearOf('#FFF')).toBe('rgba(255, 255, 255, 0)');
  });
});

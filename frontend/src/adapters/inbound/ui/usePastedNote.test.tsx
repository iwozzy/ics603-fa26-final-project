import { renderHook } from '@testing-library/react-native';
import { Platform } from 'react-native';
import { usePastedNote } from './usePastedNote';

type Listener = (event: unknown) => void;
function target() {
  const listeners = new Map<string, Listener>();
  return {
    listeners,
    addEventListener: jest.fn((type: string, listener: Listener) => { listeners.set(type, listener); }),
    removeEventListener: jest.fn((type: string) => { listeners.delete(type); }),
  };
}
const paste = (text: string | null) => ({
  clipboardData: text === null ? undefined : { getData: (type: string) => type === 'text/plain' ? text : '' },
  preventDefault: jest.fn(),
});

afterEach(() => { jest.restoreAllMocks(); });

describe('on web', () => {
  beforeEach(() => { jest.replaceProperty(Platform, 'OS', 'web'); });

  test('a long paste becomes a note and is not inserted as text', async () => {
    const node = target(), onNote = jest.fn();
    await renderHook(() => usePastedNote({ current: node }, onNote));
    const event = paste('  ' + 'n'.repeat(40) + '  ');
    node.listeners.get('paste')!(event);
    expect(onNote).toHaveBeenCalledWith('n'.repeat(40));
    expect(event.preventDefault).toHaveBeenCalled();
  });

  test('a short paste, or one without clipboard data, inserts as usual', async () => {
    const node = target(), onNote = jest.fn();
    await renderHook(() => usePastedNote({ current: node }, onNote));
    for (const event of [paste('Alien'), paste(null)]) {
      node.listeners.get('paste')!(event);
      expect(event.preventDefault).not.toHaveBeenCalled();
    }
    expect(onNote).not.toHaveBeenCalled();
  });

  test('unmounting removes the listener', async () => {
    const node = target();
    const hook = await renderHook(() => usePastedNote({ current: node }, jest.fn()));
    await hook.unmount();
    expect(node.removeEventListener).toHaveBeenCalledWith('paste', expect.any(Function));
    expect(node.listeners.has('paste')).toBe(false);
  });
});

test('off web no listener is added', async () => {
  jest.replaceProperty(Platform, 'OS', 'ios');
  const node = target();
  await renderHook(() => usePastedNote({ current: node }, jest.fn()));
  expect(node.addEventListener).not.toHaveBeenCalled();
});

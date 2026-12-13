import { act, renderHook } from '@testing-library/react-native';
import { useReveal } from './useReveal';

type State = 'loading' | 'failed' | 'loaded';

beforeEach(() => { jest.useFakeTimers(); });
afterEach(() => { jest.useRealTimers(); });

const setup = (state: State, expected: number) =>
  renderHook(({ state, expected }: { state: State; expected: number }) => useReveal(state, expected), { initialProps: { state, expected } });

it('reveals once every expected photo settled', async () => {
  const { result, rerender } = await setup('loading', 2);
  expect(result.current.revealed).toBe(false);
  await rerender({ state: 'loaded', expected: 2 });
  expect(result.current.revealed).toBe(false);
  await act(() => { result.current.settle(); });
  expect(result.current.revealed).toBe(false);
  await act(() => { result.current.settle(); });
  expect(result.current.revealed).toBe(true);
});

it('reveals 700 ms after loading even if photos never settle', async () => {
  const { result, rerender } = await setup('loading', 4);
  await act(() => { jest.advanceTimersByTime(5000); });
  expect(result.current.revealed).toBe(false);
  await rerender({ state: 'loaded', expected: 4 });
  await act(() => { jest.advanceTimersByTime(699); });
  expect(result.current.revealed).toBe(false);
  await act(() => { jest.advanceTimersByTime(1); });
  expect(result.current.revealed).toBe(true);
});

it('reveals at once on failure', async () => {
  const { result, rerender } = await setup('loading', 4);
  await rerender({ state: 'failed', expected: 0 });
  expect(result.current.revealed).toBe(true);
});

it('reveals at once with nothing expected', async () => {
  const { result } = await setup('loaded', 0);
  expect(result.current.revealed).toBe(true);
});

it('unmounting during the hold fires nothing', async () => {
  const error = jest.spyOn(console, 'error').mockImplementation(() => {});
  const set = jest.spyOn(global, 'setTimeout');
  const clear = jest.spyOn(global, 'clearTimeout');
  const { result, unmount } = await setup('loaded', 4);
  const hold = set.mock.results[set.mock.calls.findIndex(([, ms]) => ms === 700)].value;
  await act(() => { jest.advanceTimersByTime(300); });
  expect(result.current.revealed).toBe(false);
  await unmount();
  expect(clear).toHaveBeenCalledWith(hold);
  expect(() => jest.advanceTimersByTime(1000)).not.toThrow();
  expect(error).not.toHaveBeenCalled();
  error.mockRestore();
});

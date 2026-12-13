import { act, render, screen } from '@testing-library/react-native';
import { AccessibilityInfo, StyleSheet } from 'react-native';
import { LoadingPulse } from './LoadingPulse';

beforeEach(() => { jest.useFakeTimers(); });
afterEach(() => { jest.useRealTimers(); jest.restoreAllMocks(); });

const circle = () => StyleSheet.flatten(screen.getByTestId('movie-details-loading').props.style);
const scale = () => (circle().transform as { scale: number }[] | undefined)?.find(t => 'scale' in t)?.scale ?? 1;

it('is a labelled progress indicator', async () => {
  await render(<LoadingPulse colors={['#112233']} />);
  const pulse = screen.getByRole('progressbar', { name: 'Loading people' });
  expect(pulse.props.testID).toBe('movie-details-loading');
});

it('holds one colour steady', async () => {
  await render(<LoadingPulse colors={['#112233']} />);
  await act(() => { jest.advanceTimersByTime(2500); });
  expect(circle().backgroundColor).toBe('#112233');
});

it('pulses in scale', async () => {
  await render(<LoadingPulse colors={['#112233', '#445566']} />);
  const seen = new Set<number>();
  for (let i = 0; i < 20; i++) {
    await act(() => { jest.advanceTimersByTime(100); });
    seen.add(scale());
  }
  expect(seen.size).toBeGreaterThan(1);
});

it('with reduce motion, does not pulse', async () => {
  jest.spyOn(AccessibilityInfo, 'isReduceMotionEnabled').mockResolvedValue(true);
  await render(<LoadingPulse colors={['#112233', '#445566']} />);
  await act(async () => { await Promise.resolve(); });
  for (let i = 0; i < 20; i++) {
    await act(() => { jest.advanceTimersByTime(100); });
    expect(scale()).toBe(1);
  }
});

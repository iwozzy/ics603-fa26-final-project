import { act, fireEvent, render, screen } from '@testing-library/react-native';
import { StyleSheet } from 'react-native';
import { AboutModal } from './AboutModal';
import { light } from './theme';

const NOTICE = 'This product uses the TMDB API but is not endorsed or certified by TMDB.';

test('shows the TMDB notice verbatim, in the theme muted colour', async () => {
  await render(<AboutModal onClose={jest.fn()} />);
  const notice = screen.getByText(NOTICE);
  expect(StyleSheet.flatten(notice.props.style)).toMatchObject({ color: light.muted });
});

test('shows a small TMDB logo at its own aspect ratio', async () => {
  await render(<AboutModal onClose={jest.fn()} />);
  const logo = StyleSheet.flatten(screen.getByLabelText('TMDB logo').props.style);
  expect(logo.height).toBe(16);
  expect(logo.width).toBeCloseTo(16 * 273.42 / 35.52, 0);
});

test('is a modal dialog named About Lumière', async () => {
  await render(<AboutModal onClose={jest.fn()} />);
  const card = screen.getByTestId('about');
  expect(card.props.role).toBe('dialog');
  expect(card.props['aria-label']).toBe('About Lumière');
});

test('backdrop press and onRequestClose call onClose; pressing the card does not', async () => {
  const onClose = jest.fn();
  await render(<AboutModal onClose={onClose} />);
  await fireEvent.press(screen.getByText(NOTICE));
  expect(onClose).not.toHaveBeenCalled();
  await fireEvent.press(screen.getByLabelText('Close about', { includeHiddenElements: true }));
  expect(onClose).toHaveBeenCalledTimes(1);
  const modal = screen.container.queryAll(node => typeof node.type === 'string' && node.type.endsWith('Modal'))[0];
  await act(() => modal.props.onRequestClose());
  expect(onClose).toHaveBeenCalledTimes(2);
});

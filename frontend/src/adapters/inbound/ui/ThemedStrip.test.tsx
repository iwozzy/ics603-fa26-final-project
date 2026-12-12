import { render, screen } from '@testing-library/react-native';
import { StyleSheet } from 'react-native';
// The lint resolver maps both paths to the .web file; they are the native and web modules.
// eslint-disable-next-line import/no-duplicates
import { ThemedStrip as NativeStrip } from './ThemedStrip';
// eslint-disable-next-line import/no-duplicates
import { ThemedStrip as WebStrip } from './ThemedStrip.web';

const GRADIENT = 'linear-gradient(90deg, #111111, #222222, #333333, #444444, #555555)';

it('draws a prominent 48 px band on web', async () => {
  const view = await render(<WebStrip gradient={GRADIENT} />);
  const strip = view.toJSON();
  if (strip === null || Array.isArray(strip)) throw new Error('expected one element');
  expect(strip.props.style).toMatchObject({ height: 48, backgroundImage: GRADIENT });
});

it('fades its lower edge into the modal below on web', async () => {
  const view = await render(<WebStrip gradient={GRADIENT} />);
  const strip = view.toJSON();
  if (strip === null || Array.isArray(strip)) throw new Error('expected one element');
  const fade = 'linear-gradient(to bottom, #000 80%, transparent)';
  expect(strip.props.style).toMatchObject({ maskImage: fade, WebkitMaskImage: fade });
});

it('draws the same 48 px band natively', async () => {
  await render(<NativeStrip gradient={null} />);
  expect(StyleSheet.flatten(screen.getByTestId('movie-details-strip').props.style)).toMatchObject({ height: 48 });
});

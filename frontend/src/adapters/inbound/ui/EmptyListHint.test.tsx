import { render, screen } from '@testing-library/react-native';
import { EmptyListHint } from './EmptyListHint';
import { light } from './theme';
import { type } from './typography';

test('the hint is centred and fainter than the example hints, with no shadow', async () => {
  await render(<EmptyListHint text="A list of cast & crew you follow" />);
  const text = screen.getByText('A list of cast & crew you follow');
  expect(text).toHaveStyle({ ...type.hint, textAlign: 'center', color: light.emptyHint });
  // Fainter than colors.hint, which the example searches use.
  expect(text).not.toHaveStyle({ color: light.hint });
  expect(text.props.style).not.toHaveProperty('textShadowColor');
  expect(text.props.style).not.toHaveProperty('textShadowOffset');
});

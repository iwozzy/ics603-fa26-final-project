import { render, screen } from '@testing-library/react-native';
import { EmptyListHint } from './EmptyListHint';

test('the hint is centred and fainter than the example hints, with no shadow', async () => {
  await render(<EmptyListHint text="A list of cast & crew you follow" />);
  const text = screen.getByText('A list of cast & crew you follow');
  expect(text).toHaveStyle({ textAlign: 'center', fontSize: 15, lineHeight: 23 });
  // Fainter than colors.hint (#737b85), which the example searches use.
  expect(text).not.toHaveStyle({ color: '#737b85' });
  expect(text.props.style).not.toHaveProperty('textShadowColor');
  expect(text.props.style).not.toHaveProperty('textShadowOffset');
});

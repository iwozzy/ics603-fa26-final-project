import { render } from '@testing-library/react-native';
import { Text } from 'react-native';
import { ActionBackdrop } from './ActionBackdrop.web';
// The light theme's page background; tests render in the light scheme.
const BACKGROUND = '#faf7f1';

async function backdropStyle(revealed: boolean) {
  const view = await render(<ActionBackdrop revealed={revealed}><Text>Add +</Text></ActionBackdrop>);
  const node = view.toJSON();
  if (node === null || Array.isArray(node)) throw new Error('expected one element');
  expect(node.type).toBe('div');
  expect(node.props['data-testid']).toBe('action-backdrop');
  return node.props.style as Record<string, unknown>;
}

test.each([false, true])('the web backdrop fades the row into the page and never takes pointer events (revealed: %s)', async revealed => {
  const style = await backdropStyle(revealed);
  expect(style).toMatchObject({
    position: 'absolute', top: 0, bottom: 0, right: 0,
    display: 'flex', flexDirection: 'row', alignItems: 'center', paddingLeft: 56,
    pointerEvents: 'none', opacity: revealed ? 1 : 0,
  });
  expect(style.backgroundImage).toContain('linear-gradient(to right');
  expect(style.backgroundImage).toContain(BACKGROUND);
});

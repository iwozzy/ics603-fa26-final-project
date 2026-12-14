import { fireEvent, render, screen, within } from '@testing-library/react-native';
import { useState, type ReactNode } from 'react';
import { Platform, Text, View } from 'react-native';
import { RevealActionRow, type RevealAction } from './RevealActionRow';

beforeEach(() => { jest.replaceProperty(Platform, 'OS', 'web'); });
afterEach(() => { jest.restoreAllMocks(); });
const pill = (node: Parameters<typeof within>[0]) => within(node).getByTestId('pill');
const pointer = (pointerType = 'touch') => ({ pointerType, clientX: 0, clientY: 0, pointerId: 1 });

function Harness({ add, seen }: { add: () => void; seen: () => void }) {
  const [selected, setSelected] = useState(false);
  const actions: readonly RevealAction[] = [
    { kind: 'button', label: 'Add +', tone: 'primary', onActivate: add },
    { kind: 'button', label: 'Seen?', tone: 'primary', onActivate: seen },
  ];
  return <RevealActionRow rowId="row" actions={actions} touchSelected={selected} onTouchSelect={() => setSelected(true)}>
    {(group: ReactNode) => <View><Text>About Time</Text>{group}</View>}
  </RevealActionRow>;
}

test('two button actions reveal together on hover', async () => {
  await render(<Harness add={jest.fn()} seen={jest.fn()} />);
  const [add, seen] = [screen.getByRole('button', { name: 'Add +' }), screen.getByRole('button', { name: 'Seen?' })];
  expect(add).toHaveStyle({ opacity: 0, pointerEvents: 'none' });
  expect(seen).toHaveStyle({ opacity: 0, pointerEvents: 'none' });
  await fireEvent(screen.getByText('About Time'), 'pointerEnter', pointer('mouse'));
  expect(add).toHaveStyle({ opacity: 1, pointerEvents: 'auto' });
  expect(seen).toHaveStyle({ opacity: 1, pointerEvents: 'auto' });
  await fireEvent(screen.getByText('About Time'), 'pointerLeave', pointer('mouse'));
  expect(add).toHaveStyle({ opacity: 0 });
});

test.each(['Add +', 'Seen?'])('keyboard focus of %s reveals both and outlines only the focused action', async label => {
  await render(<Harness add={jest.fn()} seen={jest.fn()} />);
  const focused = screen.getByRole('button', { name: label });
  const other = screen.getByRole('button', { name: label === 'Add +' ? 'Seen?' : 'Add +' });
  await fireEvent(focused, 'focus');
  expect(focused).toHaveStyle({ opacity: 1 });
  expect(pill(focused)).toHaveStyle({ borderColor: '#a97b26', borderWidth: 2 });
  expect(other).toHaveStyle({ opacity: 1 });
  expect(pill(other)).toHaveStyle({ borderColor: '#1a1b1b', borderWidth: 1 });
  await fireEvent(focused, 'blur');
  expect(other).toHaveStyle({ opacity: 0 });
});

test('first touch tap on a hidden button does not activate; second tap activates only that button', async () => {
  const add = jest.fn(), seen = jest.fn();
  await render(<Harness add={add} seen={seen} />);
  const seenButton = screen.getByRole('button', { name: 'Seen?' });
  await fireEvent(seenButton, 'pointerDown', pointer()); await fireEvent(seenButton, 'pointerUp', pointer());
  await fireEvent.press(seenButton);
  expect(seen).not.toHaveBeenCalled(); expect(add).not.toHaveBeenCalled();
  expect(seenButton).toHaveStyle({ opacity: 1 });
  expect(screen.getByRole('button', { name: 'Add +' })).toHaveStyle({ opacity: 1 });
  await fireEvent(seenButton, 'pointerDown', pointer()); await fireEvent(seenButton, 'pointerUp', pointer());
  await fireEvent.press(seenButton);
  expect(seen).toHaveBeenCalledTimes(1); expect(add).not.toHaveBeenCalled();
});

test('statuses are not buttons', async () => {
  await render(<RevealActionRow rowId="row" actions={[{ kind: 'status', label: 'Added' }, { kind: 'status', label: 'Seen' }]} touchSelected={false} onTouchSelect={() => {}}>
    {group => <View><Text>About Time</Text>{group}</View>}
  </RevealActionRow>);
  expect(screen.queryAllByRole('button')).toHaveLength(0);
  expect(screen.getAllByRole('status').map(node => node.props.accessibilityLabel)).toEqual(['Added ✓', 'Seen ✓']);
  expect(screen.getByText('Seen ✓')).toBeTruthy();
  for (const status of screen.getAllByRole('status')) expect(pill(status)).not.toHaveStyle({ borderWidth: 1 });
});

test('a keyboard-focused status shows a gold ring, though it has no border', async () => {
  await render(<RevealActionRow rowId="row" actions={[{ kind: 'status', label: 'Following' }]} touchSelected={false} onTouchSelect={() => {}}>
    {group => <View><Text>Person</Text>{group}</View>}
  </RevealActionRow>);
  const status = screen.getByRole('status');
  await fireEvent(status, 'focus');
  expect(status).toHaveStyle({ opacity: 1 });
  expect(pill(status)).toHaveStyle({ outlineColor: '#a97b26', outlineWidth: 2, outlineStyle: 'solid', borderRadius: 999 });
});

test('every action keeps a 44px hit area around a smaller pill', async () => {
  await render(<Harness add={jest.fn()} seen={jest.fn()} />);
  for (const button of screen.getAllByRole('button')) expect(button).toHaveStyle({ minHeight: 44 });
});

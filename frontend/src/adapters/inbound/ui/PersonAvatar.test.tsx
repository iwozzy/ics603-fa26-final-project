import { fireEvent, render, screen } from '@testing-library/react-native';
import { StyleSheet } from 'react-native';
import { PersonAvatar } from './PersonAvatar';
import { light } from './theme';

it('calls onSettled on load', async () => {
  const onSettled = jest.fn();
  await render(<PersonAvatar name="Brad" imageUrl="https://image.test/a.jpg" onSettled={onSettled} />);
  expect(onSettled).not.toHaveBeenCalled();
  await fireEvent(screen.getByLabelText('Brad profile'), 'load');
  await fireEvent(screen.getByLabelText('Brad profile'), 'load');
  expect(onSettled).toHaveBeenCalledTimes(1);
});

it('calls onSettled on error', async () => {
  const onSettled = jest.fn();
  await render(<PersonAvatar name="Brad" imageUrl="https://image.test/a.jpg" onSettled={onSettled} />);
  await fireEvent(screen.getByLabelText('Brad profile'), 'error');
  // The failed photo becomes a silhouette without a second call.
  expect(screen.getByLabelText('Brad silhouette')).toBeTruthy();
  expect(onSettled).toHaveBeenCalledTimes(1);
});

it('calls onSettled once for a silhouette', async () => {
  const onSettled = jest.fn();
  const view = await render(<PersonAvatar name="Brad" imageUrl={null} onSettled={onSettled} />);
  await view.rerender(<PersonAvatar name="Brad" imageUrl={null} onSettled={onSettled} />);
  expect(onSettled).toHaveBeenCalledTimes(1);
});

it('calls onSettled again for a new photo', async () => {
  const onSettled = jest.fn();
  const view = await render(<PersonAvatar name="Brad" imageUrl="https://image.test/a.jpg" onSettled={onSettled} />);
  await fireEvent(screen.getByLabelText('Brad profile'), 'load');
  await view.rerender(<PersonAvatar name="Brad" imageUrl="https://image.test/b.jpg" onSettled={onSettled} />);
  await fireEvent(screen.getByLabelText('Brad profile'), 'load');
  expect(onSettled).toHaveBeenCalledTimes(2);
});

test('a loaded photo stays in full colour, with a hairline border', async () => {
  await render(<PersonAvatar name="Ann" imageUrl="https://image.test/a.jpg" />);
  const photo = StyleSheet.flatten(screen.getByLabelText('Ann profile').props.style);
  expect(photo).toMatchObject({ borderWidth: 1, borderColor: light.avatarBorder });
  expect(photo.filter).toBeUndefined();
  expect(photo.tintColor).toBeUndefined();
});

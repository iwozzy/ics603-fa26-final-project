import { act, render, screen } from '@testing-library/react-native';
import { Dimensions, StyleSheet } from 'react-native';
import { SearchTabs } from './SearchTabs';
import { WatchlistTabs } from './WatchlistTabs';

const labelStyle = (name: string) => StyleSheet.flatten(screen.getByText(name).props.style);

test.each([[1000, 28], [400, 28], [375, 28], [360, 28], [359, 24], [320, 24]])('at %i px the labels keep the large Search style at %i px', async (width, fontSize) => {
  const window = Dimensions.get('window');
  const screenSize = Dimensions.get('screen');
  try {
    await act(() => Dimensions.set({ window: { ...window, width }, screen: { ...screenSize, width } }));
    const watchlist = await render(<WatchlistTabs selected="saved" onSelect={jest.fn()} />);
    const selected = labelStyle('Saved'); const unselected = labelStyle('Seen');
    await watchlist.unmount();
    await render(<SearchTabs selected="people" onSelect={jest.fn()} />);
    const search = { selected: labelStyle('Cast & Crew'), unselected: labelStyle('Movies') };
    expect(selected).toEqual({ ...search.selected, fontSize });
    expect(unselected).toEqual({ ...search.unselected, fontSize });
    expect(selected.textTransform).toBeUndefined();
  } finally {
    await act(() => Dimensions.set({ window, screen: screenSize }));
  }
});

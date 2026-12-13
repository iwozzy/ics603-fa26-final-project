import { useEffect, useState } from 'react';
import { Animated, StyleSheet, Text, View } from 'react-native';
import { MovieSearchResults } from './MovieSearchResults';
import { SpellWand } from './SpellWand';
import { useSuggestMovies } from './useSuggestMovies';

const FADE_MS = 300;

/** The wand, then up to three suggestions; a failure or no suggestions leaves the panel blank. */
export function SuggestedPanel({ active }: { active: boolean }) {
  const { phase, movies, cast } = useSuggestMovies();
  const casting = phase === 'casting';
  const settled = phase === 'results' || phase === 'blank';
  const [fade] = useState(() => new Animated.Value(1));
  const [wandGone, setWandGone] = useState(false);
  useEffect(() => {
    if (!settled) return;
    const animation = Animated.timing(fade, { toValue: 0, duration: FADE_MS, useNativeDriver: false });
    animation.start(() => { setWandGone(true); });
    return () => { animation.stop(); };
  }, [settled, fade]);
  return <View testID="suggested-panel" aria-busy={casting} style={styles.panel}>
    <View testID="suggestion-status" aria-live="polite" accessibilityLiveRegion="polite" style={styles.visuallyHidden}>
      {casting ? <Text>Lumière is finding suggestions</Text> : null}
    </View>
    {wandGone ? null : <Animated.View style={{ opacity: fade }}><SpellWand casting={casting || settled} onCast={cast} /></Animated.View>}
    {wandGone && phase === 'results'
      ? <MovieSearchResults active={active} movies={movies} resultSetKey="suggestions" testIdPrefix="movie-suggestion-" />
      : null}
  </View>;
}

const styles = StyleSheet.create({
  panel: { width: '100%', maxWidth: 880, alignSelf: 'center' },
  visuallyHidden: { position: 'absolute', width: 1, height: 1, overflow: 'hidden', opacity: 0 },
});

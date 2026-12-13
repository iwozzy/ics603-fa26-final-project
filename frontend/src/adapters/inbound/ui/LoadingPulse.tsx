import { useEffect, useState } from 'react';
import { AccessibilityInfo, Animated, Easing, StyleSheet, View } from 'react-native';

const SIZE = 56;
const PULSE_MS = 900;
const COLOR_MS = 1400;
const SLOW_COLOR_MS = 4000;

function useReduceMotion(): boolean {
  const [reduce, setReduce] = useState(false);
  useEffect(() => {
    let active = true;
    AccessibilityInfo.isReduceMotionEnabled().then(value => { if (active) setReduce(value); }, () => {});
    const subscription = AccessibilityInfo.addEventListener('reduceMotionChanged', setReduce);
    return () => { active = false; subscription.remove(); };
  }, []);
  return reduce;
}

/**
 * A centred circle that pulses and moves through `colors` while people load.
 * One colour holds steady; with reduce motion only the colour moves, slowly.
 */
export function LoadingPulse({ colors }: { colors: readonly string[] }) {
  const reduceMotion = useReduceMotion();
  const [pulse] = useState(() => new Animated.Value(0));
  const [hue] = useState(() => new Animated.Value(0));

  useEffect(() => {
    if (reduceMotion) { pulse.setValue(0); return; }
    const loop = Animated.loop(Animated.sequence([
      Animated.timing(pulse, { toValue: 1, duration: PULSE_MS, easing: Easing.inOut(Easing.ease), useNativeDriver: false }),
      Animated.timing(pulse, { toValue: 0, duration: PULSE_MS, easing: Easing.inOut(Easing.ease), useNativeDriver: false }),
    ]));
    loop.start();
    return () => { loop.stop(); };
  }, [pulse, reduceMotion]);

  useEffect(() => {
    if (colors.length < 2) return;
    hue.setValue(0);
    const duration = reduceMotion ? SLOW_COLOR_MS : COLOR_MS;
    // Through every colour and back to the first, so the loop has no jump.
    const loop = Animated.loop(Animated.timing(hue, { toValue: colors.length, duration: duration * colors.length, easing: Easing.linear, useNativeDriver: false }));
    loop.start();
    return () => { loop.stop(); };
  }, [hue, colors.length, reduceMotion]);

  const backgroundColor = colors.length < 2
    ? colors[0]
    : hue.interpolate({ inputRange: colors.map((_, i) => i).concat(colors.length), outputRange: [...colors, colors[0]] });
  const scale = pulse.interpolate({ inputRange: [0, 1], outputRange: [0.8, 1.1] });
  const opacity = pulse.interpolate({ inputRange: [0, 1], outputRange: [0.55, 1] });
  const motion = reduceMotion ? {} : { opacity, transform: [{ scale }] };

  return <View style={styles.centre} pointerEvents="none">
    <Animated.View testID="movie-details-loading" accessible accessibilityRole="progressbar" accessibilityLabel="Loading people"
      style={[styles.circle, { backgroundColor }, motion]} />
  </View>;
}

const styles = StyleSheet.create({
  centre: { position: 'absolute', top: 0, right: 0, bottom: 0, left: 0, alignItems: 'center', justifyContent: 'center' },
  circle: { width: SIZE, height: SIZE, borderRadius: SIZE / 2 },
});

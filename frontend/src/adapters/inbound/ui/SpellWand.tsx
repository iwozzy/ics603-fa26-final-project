import { useEffect, useState } from 'react';
import { Animated, Easing, Pressable, StyleSheet, View } from 'react-native';
import { useReduceMotion } from './useReduceMotion';
import { useTheme } from './theme';

export const SPARK_COLORS = ['#F6C453', '#F2A93B', '#EE8A3C', '#FFD98A', '#E8B04A', '#F59E5B'] as const;
const SWISH_MS = 520;
const SPARK_MS = 1600;
const SPARK_COUNT = 7;
const SLOW_COLOR_MS = 4000;
// Where each spark leaves the tip and how far it drifts sideways as it falls.
const DRIFT = [-14, 8, -4, 16, -10, 4, 12];

function Spark({ index }: { index: number }) {
  const [progress] = useState(() => new Animated.Value(0));
  useEffect(() => {
    const loop = Animated.loop(Animated.sequence([
      Animated.delay(SWISH_MS * 0.6 + index * (SPARK_MS / SPARK_COUNT)),
      Animated.timing(progress, { toValue: 1, duration: SPARK_MS, easing: Easing.out(Easing.quad), useNativeDriver: false }),
      Animated.timing(progress, { toValue: 0, duration: 0, useNativeDriver: false }),
    ]));
    loop.start();
    return () => { loop.stop(); };
  }, [progress, index]);
  const size = 4 + (index % 3) * 2;
  return <Animated.View testID="spell-spark" pointerEvents="none" style={[styles.spark, {
    width: size, height: size, borderRadius: size / 2, backgroundColor: SPARK_COLORS[index % SPARK_COLORS.length],
    opacity: progress.interpolate({ inputRange: [0, 0.1, 0.7, 1], outputRange: [0, 1, 0.7, 0] }),
    transform: [
      { translateX: progress.interpolate({ inputRange: [0, 1], outputRange: [0, DRIFT[index % DRIFT.length]] }) },
      { translateY: progress.interpolate({ inputRange: [0, 1], outputRange: [0, 70] }) },
      { scale: progress.interpolate({ inputRange: [0, 1], outputRange: [1, 0.4] }) },
    ],
  }]} />;
}

/** A wand that swishes, then sheds warm sparks while Lumière looks for suggestions. */
export function SpellWand({ casting, onCast }: { casting: boolean; onCast(): void }) {
  const colors = useTheme();
  const reduceMotion = useReduceMotion();
  const [swish] = useState(() => new Animated.Value(0));
  const [hue] = useState(() => new Animated.Value(0));
  useEffect(() => {
    if (!casting || reduceMotion) { swish.setValue(0); return; }
    const animation = Animated.sequence([
      Animated.timing(swish, { toValue: 1, duration: SWISH_MS * 0.4, easing: Easing.out(Easing.quad), useNativeDriver: false }),
      Animated.timing(swish, { toValue: -0.5, duration: SWISH_MS * 0.35, easing: Easing.inOut(Easing.quad), useNativeDriver: false }),
      Animated.timing(swish, { toValue: 0, duration: SWISH_MS * 0.25, easing: Easing.in(Easing.quad), useNativeDriver: false }),
    ]);
    animation.start();
    return () => { animation.stop(); };
  }, [casting, reduceMotion, swish]);
  useEffect(() => {
    // With reduced motion the only sign of the spell is the tip slowly changing colour.
    if (!casting || !reduceMotion) { hue.setValue(0); return; }
    const loop = Animated.loop(Animated.timing(hue, { toValue: SPARK_COLORS.length, duration: SLOW_COLOR_MS * SPARK_COLORS.length, easing: Easing.linear, useNativeDriver: false }));
    loop.start();
    return () => { loop.stop(); };
  }, [casting, reduceMotion, hue]);
  const rotate = swish.interpolate({ inputRange: [-1, 0, 1], outputRange: ['-12deg', '0deg', '-38deg'] });
  const tipColor = casting && reduceMotion
    ? hue.interpolate({ inputRange: SPARK_COLORS.map((_, i) => i).concat(SPARK_COLORS.length), outputRange: [...SPARK_COLORS, SPARK_COLORS[0]] })
    : SPARK_COLORS[0];
  return <Pressable accessibilityRole="button" accessibilityLabel="Ask Lumière for suggestions" aria-disabled={casting}
    accessibilityState={{ disabled: casting }} onPress={() => { if (!casting) onCast(); }} style={styles.button}>
    <View style={styles.stage} pointerEvents="none">
      <Animated.View style={[styles.wand, { transform: [{ rotate }] }]}>
        <Animated.View style={[styles.tip, { backgroundColor: tipColor }]} />
        <View style={[styles.stick, { backgroundColor: colors.heading }]} />
      </Animated.View>
      {casting && !reduceMotion ? <View style={styles.sparks}>
        {Array.from({ length: SPARK_COUNT }, (_, index) => <Spark key={index} index={index} />)}
      </View> : null}
    </View>
  </Pressable>;
}

const styles = StyleSheet.create({
  button: { alignSelf: 'center', padding: 12, borderRadius: 12 },
  stage: { width: 120, height: 150, alignItems: 'center' },
  wand: { position: 'absolute', top: 20, width: 20, height: 100, alignItems: 'center', transformOrigin: 'bottom' },
  tip: { width: 18, height: 18, borderRadius: 4, transform: [{ rotate: '45deg' }], marginBottom: -4, zIndex: 1 },
  stick: { width: 6, height: 86, borderRadius: 3 },
  sparks: { position: 'absolute', top: 24, width: 0, height: 0, alignItems: 'center' },
  spark: { position: 'absolute' },
});

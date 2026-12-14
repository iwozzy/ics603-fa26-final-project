import { useEffect, useState } from 'react';
import { Animated, Modal, Platform, Pressable, ScrollView, StyleSheet, View, useWindowDimensions } from 'react-native';
import { actionsVisible, castPeople, crewPeople } from '../../../domain/movie-details';
import type { MovieSummary } from '../../../domain/timeline';
import { CREDIT_ROW_HEIGHT, CreditRow } from './CreditRow';
import { LoadingPulse } from './LoadingPulse';
import { accessibleName, PillLabel, usePillStyles, type PillTone } from './Pill';
import { posterGradient, samplePosterPalette } from './poster-palette';
import { TabBar } from './TabBar';
import { pickPosterColors, STRIP_HEIGHT } from './strip-style';
import { ThemedStrip } from './ThemedStrip';
import { useMovieDetails } from './useMovieDetails';
import { useProfile } from './useProfile';
import { useReveal } from './useReveal';
import { useTheme, useThemedStyles, type ThemeColors } from './theme';

const TABS_HEIGHT = 12 + 44; // the tabs' top padding and a 44 px tab
const LIST_PADDING = 8;
const ACTIONS_PADDING = 16;
const ACTIONS_HEIGHT = 2 * ACTIONS_PADDING + 44; // a 44 px button
const VISIBLE_PEOPLE = 3.6;
/** The CAST rows visible without scrolling, whose photos the loading pulse waits for. */
const FIRST_PHOTOS = Math.ceil(VISIBLE_PEOPLE);
const PULSE_FADE_MS = 200;
/** Shows 3.6 people before the list scrolls; the cut-off row hints that it does. */
const CARD_HEIGHT = STRIP_HEIGHT + TABS_HEIGHT + 2 * LIST_PADDING + VISIBLE_PEOPLE * CREDIT_ROW_HEIGHT + ACTIONS_HEIGHT;

type DetailsTab = 'cast' | 'crew';
const TABS = [{ key: 'cast', label: 'CAST' }, { key: 'crew', label: 'CREW' }] as const;

/**
 * The people behind a timeline movie and its watchlist actions. Fixed size: only the
 * lists scroll. A poster-coloured pulse covers loading while both tabs draw their rows
 * beneath it; failure and empty tabs are blank. No action dismisses it.
 */
export function MovieDetailsModal({ movie, poster, onClose }: { movie: MovieSummary; poster: unknown; onClose(): void }) {
  const styles = useThemedStyles(createStyles);
  const pill = usePillStyles();
  const [focusedSlot, setFocusedSlot] = useState<number | null>(null);
  const window = useWindowDimensions();
  const { state: { following, watchlist }, save, remove, setSeen } = useProfile();
  const theme = useTheme();
  const details = useMovieDetails(movie.id);
  const [tab, setTab] = useState<DetailsTab>('cast');
  // Sampled once from the row's already loaded poster; never fetched again.
  const [{ gradient, pulseColors }] = useState(() => {
    const palette = samplePosterPalette(poster) ?? [];
    return { gradient: posterGradient(palette), pulseColors: pickPosterColors(palette).map(color => color.hex) };
  });
  const onWatchlist = watchlist.movies.some(entry => entry.id === movie.id);
  // Whether the movie was saved when the modal opened, captured once the watchlist is known.
  const [savedAtOpen, setSavedAtOpen] = useState<boolean | null>(() => watchlist.confirmed ? onWatchlist : null);
  if (savedAtOpen === null && watchlist.confirmed !== null) setSavedAtOpen(onWatchlist);

  const credits = details.status === 'loaded' ? details.details.credits : null;
  const panels = { cast: credits === null ? [] : castPeople(credits, following.people), crew: credits === null ? [] : crewPeople(credits, following.people) };
  const { revealed, settle } = useReveal(details.status, Math.min(FIRST_PHOTOS, panels.cast.length));
  const pulse = usePulseFade(revealed && details.status === 'loaded');
  const entry = watchlist.movies.find(m => m.id === movie.id);
  const showActions = watchlist.confirmed !== null && savedAtOpen !== null
    && actionsVisible({ savedAtOpen, credits, followed: following.people })
    && (entry !== undefined || watchlist.canSave);
  const target = { id: movie.id };
  const facts = { id: movie.id, title: movie.title, releaseDate: movie.releaseDate, posterImageUrl: movie.posterImageUrl, overview: movie.overview };
  const actions: { label: string; tone: PillTone; run(): void }[] = entry
    ? [{ label: 'Added', tone: 'done', run: () => remove(target) }, { ...(entry.seen ? { label: 'Seen', tone: 'done' as const } : { label: 'Seen?', tone: 'primary' as const }), run: () => setSeen(target, !entry.seen) }]
    : [{ label: 'Add +', tone: 'primary', run: () => save(facts, false) }, { label: 'Seen?', tone: 'primary', run: () => save(facts, true) }];

  const size = { width: Math.min(420, window.width - 48), height: Math.min(CARD_HEIGHT, window.height - 64) };
  return <Modal transparent visible animationType="fade" onRequestClose={onClose}>
    <View style={styles.overlay}>
      <Pressable accessibilityLabel="Close movie details" onPress={onClose} style={[StyleSheet.absoluteFill, styles.backdrop]} />
      <View role="dialog" aria-modal aria-label={movie.title} testID="movie-details" style={[styles.card, size]}>
        <ThemedStrip gradient={gradient} />
        <View style={styles.tabs}>
          <TabBar<DetailsTab> tabs={TABS} selected={tab} onSelect={setTab} label="Movie people" idPrefix="movie-details" size="compact" />
        </View>
        <View style={styles.list}>
          {/* Both panels are drawn once loaded; the inactive one keeps its rows, photos and scroll position. */}
          {credits !== null && TABS.map(({ key }) => {
            const active = key === tab;
            return <ScrollView key={key} testID={'movie-details-panel-' + key} nativeID={'movie-details-panel-' + key} role="tabpanel"
              aria-labelledby={'movie-details-tab-' + key} aria-hidden={!active} pointerEvents={active ? 'auto' : 'none'} tabIndex={active ? undefined : -1}
              style={[styles.panel, !active && styles.hiddenPanel]} contentContainerStyle={styles.listContent}>
              {panels[key].map((person, index) => <CreditRow key={person.key} testID={'credit-row-' + key + '-' + person.key} person={person}
                onSettled={key === 'cast' && index < FIRST_PHOTOS ? settle : undefined} />)}
            </ScrollView>;
          })}
          {details.status !== 'failed' && !pulse.gone && <Animated.View aria-hidden={revealed} pointerEvents="none" style={[StyleSheet.absoluteFill, { opacity: pulse.opacity }]}>
            <LoadingPulse colors={pulseColors.length ? pulseColors : [theme.border, theme.muted]} />
          </Animated.View>}
        </View>
        {showActions && <View style={styles.actions}>
          {/* Keyed by slot, not label: a press relabels its button, and a remount would drop keyboard focus. */}
          {actions.map((action, slot) => <Pressable key={slot} accessibilityRole="button" accessibilityLabel={accessibleName(action.label, action.tone)} onPress={() => { action.run(); }}
            onFocus={() => setFocusedSlot(Platform.OS !== 'web' || document.activeElement?.matches(':focus-visible') ? slot : null)}
            onBlur={() => setFocusedSlot(current => current === slot ? null : current)} style={pill.hit}>
            <View testID="pill" style={[pill.pill(action.tone), focusedSlot === slot && pill.focused]}><PillLabel label={action.label} tone={action.tone} /></View>
          </Pressable>)}
        </View>}
      </View>
    </View>
  </Modal>;
}

/** Once `leaving`, fades the pulse out and then reports it gone. */
function usePulseFade(leaving: boolean): { opacity: Animated.Value; gone: boolean } {
  const [opacity] = useState(() => new Animated.Value(1));
  const [gone, setGone] = useState(false);
  useEffect(() => {
    if (!leaving) return;
    const fade = Animated.timing(opacity, { toValue: 0, duration: PULSE_FADE_MS, useNativeDriver: false });
    fade.start(({ finished }) => { if (finished) setGone(true); });
    return () => { fade.stop(); };
  }, [leaving, opacity]);
  return { opacity, gone };
}

const createStyles = (colors: ThemeColors) => StyleSheet.create({
  overlay: { flex: 1, alignItems: 'center', justifyContent: 'center' },
  backdrop: { backgroundColor: 'rgba(20, 17, 15, 0.45)' },
  card: { borderRadius: 6, overflow: 'hidden', backgroundColor: colors.background, boxShadow: '0 24px 70px rgba(0, 0, 0, 0.35)' },
  tabs: { alignItems: 'center', paddingTop: 12, paddingHorizontal: 16, flexShrink: 0 },
  list: { flex: 1 },
  panel: { flex: 1 },
  // Hidden but laid out, so its photos load and its scroll position stays.
  hiddenPanel: { position: 'absolute', top: 0, right: 0, bottom: 0, left: 0, opacity: 0 },
  listContent: { paddingHorizontal: 20, paddingVertical: LIST_PADDING },
  actions: { flexDirection: 'row', justifyContent: 'flex-end', gap: 8, padding: ACTIONS_PADDING, flexShrink: 0 },
});

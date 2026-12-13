import { useState } from 'react';
import { Modal, Pressable, ScrollView, StyleSheet, Text, View, useWindowDimensions } from 'react-native';
import { actionsVisible, castPeople, crewPeople, followingPeople } from '../../../domain/movie-details';
import type { MovieSummary } from '../../../domain/timeline';
import { CREDIT_ROW_HEIGHT, CreditRow } from './CreditRow';
import { posterGradient, samplePosterPalette } from './poster-palette';
import { TabBar } from './TabBar';
import { STRIP_HEIGHT } from './strip-style';
import { ThemedStrip } from './ThemedStrip';
import { useMovieDetails } from './useMovieDetails';
import { useProfile } from './useProfile';
import { useThemedStyles, type ThemeColors } from './theme';

const TABS_HEIGHT = 12 + 44; // the tabs' top padding and a 44 px tab
const LIST_PADDING = 8;
const ACTIONS_PADDING = 16;
const ACTIONS_HEIGHT = 2 * ACTIONS_PADDING + 44; // a 44 px button
const VISIBLE_PEOPLE = 3.6;
/** Shows 3.6 people before the list scrolls; the cut-off row hints that it does. */
const CARD_HEIGHT = STRIP_HEIGHT + TABS_HEIGHT + 2 * LIST_PADDING + VISIBLE_PEOPLE * CREDIT_ROW_HEIGHT + ACTIONS_HEIGHT;

type DetailsTab = 'following' | 'cast' | 'crew';
const TABS = [{ key: 'following', label: 'FOLLOWING' }, { key: 'cast', label: 'CAST' }, { key: 'crew', label: 'CREW' }] as const;

/**
 * The people behind a timeline movie and its watchlist actions. Fixed size: only the
 * list scrolls. Loading, failure and empty tabs are blank. No action dismisses it.
 */
export function MovieDetailsModal({ movie, poster, onClose }: { movie: MovieSummary; poster: unknown; onClose(): void }) {
  const styles = useThemedStyles(createStyles);
  const window = useWindowDimensions();
  const { state: { following, watchlist }, save, remove, setSeen } = useProfile();
  const details = useMovieDetails(movie.id);
  const [tab, setTab] = useState<DetailsTab>('following');
  // Sampled once from the row's already loaded poster; never fetched again.
  const [gradient] = useState(() => posterGradient(samplePosterPalette(poster) ?? []));
  const onWatchlist = watchlist.movies.some(entry => entry.id === movie.id);
  // Whether the movie was saved when the modal opened, captured once the watchlist is known.
  const [savedAtOpen, setSavedAtOpen] = useState<boolean | null>(() => watchlist.confirmed ? onWatchlist : null);
  if (savedAtOpen === null && watchlist.confirmed !== null) setSavedAtOpen(onWatchlist);

  const credits = details?.credits ?? null;
  const people = credits === null ? [] : tab === 'following' ? followingPeople(credits, following.people) : tab === 'cast' ? castPeople(credits) : crewPeople(credits);
  const entry = watchlist.movies.find(m => m.id === movie.id);
  const showActions = watchlist.confirmed !== null && savedAtOpen !== null
    && actionsVisible({ savedAtOpen, credits, followed: following.people })
    && (entry !== undefined || watchlist.canSave);
  const target = { id: movie.id };
  const facts = { id: movie.id, title: movie.title, releaseDate: movie.releaseDate, posterImageUrl: movie.posterImageUrl, overview: movie.overview };
  const actions = entry
    ? [{ label: 'Added', run: () => remove(target) }, { label: entry.seen ? 'Seen ✔' : 'Seen?', run: () => setSeen(target, !entry.seen) }]
    : [{ label: 'Add +', run: () => save(facts, false) }, { label: 'Seen?', run: () => save(facts, true) }];

  const size = { width: Math.min(480, window.width - 32), height: Math.min(CARD_HEIGHT, window.height - 64) };
  return <Modal transparent visible animationType="fade" onRequestClose={onClose}>
    <View style={styles.overlay}>
      <Pressable accessibilityLabel="Close movie details" onPress={onClose} style={[StyleSheet.absoluteFill, styles.backdrop]} />
      <View role="dialog" aria-modal aria-label={movie.title} testID="movie-details" style={[styles.card, size]}>
        <ThemedStrip gradient={gradient} />
        <View style={styles.tabs}>
          <TabBar<DetailsTab> tabs={TABS} selected={tab} onSelect={setTab} label="Movie people" idPrefix="movie-details" size="compact" />
        </View>
        <ScrollView testID="movie-details-panel" nativeID={'movie-details-panel-' + tab} role="tabpanel" aria-labelledby={'movie-details-tab-' + tab}
          style={styles.list} contentContainerStyle={styles.listContent}>
          {people.map(person => <CreditRow key={person.key} person={person} />)}
        </ScrollView>
        {showActions && <View style={styles.actions}>
          {/* Keyed by slot, not label: a press relabels its button, and a remount would drop keyboard focus. */}
          {actions.map((action, slot) => <Pressable key={slot} accessibilityRole="button" onPress={() => { action.run(); }} style={styles.action}>
            <Text style={styles.actionText}>{action.label}</Text>
          </Pressable>)}
        </View>}
      </View>
    </View>
  </Modal>;
}

const createStyles = (colors: ThemeColors) => StyleSheet.create({
  overlay: { flex: 1, alignItems: 'center', justifyContent: 'center' },
  backdrop: { backgroundColor: 'rgba(0, 0, 0, 0.2)' },
  card: { borderRadius: 16, overflow: 'hidden', backgroundColor: colors.background },
  tabs: { alignItems: 'center', paddingTop: 12, paddingHorizontal: 16, flexShrink: 0 },
  list: { flex: 1 },
  listContent: { paddingHorizontal: 20, paddingVertical: LIST_PADDING },
  actions: { flexDirection: 'row', justifyContent: 'flex-end', gap: 8, padding: ACTIONS_PADDING, flexShrink: 0 },
  action: { minHeight: 44, justifyContent: 'center', paddingVertical: 9, paddingHorizontal: 14, borderWidth: 2, borderColor: colors.border, borderRadius: 10 },
  actionText: { fontSize: 15, color: colors.body },
});

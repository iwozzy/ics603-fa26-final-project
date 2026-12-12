import { useCallback, useRef, useState } from 'react';
import { useFocusEffect } from 'expo-router';
import { StyleSheet, View } from 'react-native';
import type { MovieSummary } from '../../../domain/timeline';
import { MovieDetailsModal } from './MovieDetailsModal';
import { TimelineList, type TimelineListHandle } from './TimelineList';
import { TimelineSearchField } from './TimelineSearchField';
import { useTimeline } from './useTimeline';

export default function TimelineScreen() {
  const { state, store, sessions } = useTimeline();
  const viewport = useRef<TimelineListHandle>(null);
  const entry = useRef(0);
  const [visibleEntry, setVisibleEntry] = useState(0);
  const [open, setOpen] = useState<{ movie: MovieSummary; poster: unknown; guest: number } | null>(null);
  useFocusEffect(useCallback(() => {
    setVisibleEntry(++entry.current);
    void store.enter();
    return () => {
      const anchor = viewport.current?.captureAnchor() ?? null;
      ++entry.current;
      store.leave(anchor);
    };
  }, [store]));

  const guest = sessions.identityGeneration;
  const active = useCallback(() => entry.current === visibleEntry && guest === sessions.identityGeneration,
    [guest, sessions, visibleEntry]);
  if (!visibleEntry) return null;
  return <View style={styles.screen}>
    <TimelineSearchField draft={state.draft} searching={state.searching}
      onChange={value => store.setDraft(value)} onSubmit={() => { void store.submit(); }}
      onClear={() => { void store.clear(); }} />
    <TimelineList ref={viewport} key={guest} state={state} active={active}
      onAnchor={(anchor, userMoved) => { if (active()) store.rememberAnchor(anchor, userMoved); }}
      onLoad={direction => { if (active()) void store.load(direction); }}
      onScrollSettled={() => { if (active()) void store.settleScroll(); }}
      onOpenMovie={(movie, poster) => { if (active()) setOpen({ movie, poster, guest }); }} />
    {/* Belongs to one guest: a guest change closes it. */}
    {open && open.guest === guest && <MovieDetailsModal movie={open.movie} poster={open.poster} onClose={() => setOpen(null)} />}
  </View>;
}

const styles = StyleSheet.create({ screen: { flex: 1, minHeight: 0 } });

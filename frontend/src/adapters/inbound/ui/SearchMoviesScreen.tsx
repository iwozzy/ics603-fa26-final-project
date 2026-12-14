import { useRef, useState, type ComponentRef } from 'react';
import * as ImagePicker from 'expo-image-picker';
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { ClearSearchButton } from './ClearSearchButton';
import { ExampleSearch } from './ExampleSearch';
import { MovieSearchResults } from './MovieSearchResults';
import { usePastedNote } from './usePastedNote';
import { resultSetKey, useSearchMovies } from './useSearchMovies';
import { useThemedStyles, type ThemeColors, useTheme } from './theme';
import { type } from './typography';
import { keyboardFocus } from './keyboardFocus';

const FIELD_ID = 'movies-search-field';
export default function SearchMoviesScreen({ active = true }: { active?: boolean }) {
  const colors = useTheme();
  const styles = useThemedStyles(createStyles);
  const state = useSearchMovies();
  const input = useRef<ComponentRef<typeof TextInput>>(null);
  const [focused, setFocused] = useState(false);
  const [buttonFocused, setButtonFocused] = useState(false);
  const [attachFocused, setAttachFocused] = useState(false);
  const selection = useRef({ start: 0, end: 0 });
  const busy = state.phase === 'loading';
  usePastedNote(input, state.attachNote);
  // What Search would submit now: the photo, the note's text (already trimmed), or the typed text.
  const currentKey = state.attachment?.kind === 'image' ? resultSetKey({ submittedAttachmentId: state.attachment.id, submittedQuery: '' })
    : state.attachment?.kind === 'note' ? state.attachment.text : state.draft.trim();
  const duplicate = busy && currentKey === resultSetKey(state);
  const submit = () => { void state.submit(); if (active) input.current?.focus(); };
  const clear = () => { state.reset(); input.current?.focus(); };
  const searchFor = (query: string) => { void state.searchFor(query); if (active) input.current?.focus(); };
  const attachImage = async () => {
    try {
      const picked = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['images'], allowsMultipleSelection: false });
      // On the web the picker returns the browser's File; nothing else is uploaded.
      const file = picked.canceled ? undefined : picked.assets[0]?.file;
      if (file) state.attach(file);
    } catch {
      // The web picker rejects files it cannot read (e.g. an empty MIME type); treat it like a cancel.
    } finally {
      if (active) input.current?.focus();
    }
  };
  // Backspace at the start, or Delete in an empty composer, removes the chip.
  const onKeyPress = (key: string, target: unknown) => {
    if (!state.attachment) return;
    // RN Web reports selection only on the DOM select event, so typing leaves the tracked copy stale;
    // prefer the input's live caret when the key event carries it.
    const live = target as { selectionStart?: unknown; selectionEnd?: unknown } | null | undefined;
    const caret = typeof live?.selectionStart === 'number' && typeof live.selectionEnd === 'number' ? { start: live.selectionStart, end: live.selectionEnd } : selection.current;
    const atStart = state.draft === '' || (caret.start === 0 && caret.end === 0);
    if ((key === 'Backspace' && atStart) || (key === 'Delete' && state.draft === '')) state.removeAttachment();
  };
  const imageIcon = <View accessible={false} style={styles.imageIcon}><View style={styles.imageSun} /><View style={styles.imageHill} /></View>;
  const noteIcon = <View accessible={false} style={styles.noteIcon}><View style={styles.noteLine} /><View style={[styles.noteLine, styles.noteLineShort]} /></View>;
  const chipLabel = state.attachment?.kind === 'note' ? 'Pasted note' : 'Attached image';
  return <ScrollView style={{ backgroundColor: colors.background }} keyboardShouldPersistTaps="handled" contentContainerStyle={styles.page}>
    <View style={styles.content}>
      <View testID={FIELD_ID} style={[styles.field, focused && styles.focused]}>
        {state.attachment ? <View accessible accessibilityLabel={chipLabel} focusable={false} style={styles.chip}>
          <Text style={styles.chipText} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">{chipLabel}</Text>{state.attachment.kind === 'note' ? noteIcon : imageIcon}
        </View> : null}
        <TextInput ref={input} onKeyPress={event => onKeyPress(event.nativeEvent.key, event.target)} onSelectionChange={event => { selection.current = event.nativeEvent.selection; }} accessibilityLabel="Search movies" placeholder="Search for movies to add" placeholderTextColor={colors.placeholder} value={state.draft} onChangeText={state.setDraft} onFocus={() => setFocused(true)} onBlur={() => setFocused(false)} style={styles.input} returnKeyType="search" blurOnSubmit={false} autoCapitalize="none" onSubmitEditing={event => {
          const native = event.nativeEvent as { isComposing?: boolean; keyCode?: number };
          if (!native.isComposing && native.keyCode !== 229) submit();
        }} />
        {state.draft !== '' || state.attachment !== null ? <ClearSearchButton onPress={clear} style={styles.clear} /> : null}
        <Pressable accessibilityRole="button" accessibilityLabel="Search" aria-busy={busy} accessibilityState={{ busy, disabled: duplicate }} disabled={duplicate} onPress={submit} onFocus={() => setButtonFocused(keyboardFocus())} onBlur={() => setButtonFocused(false)} style={[styles.search, buttonFocused && styles.buttonFocused]}>
          {duplicate ? <ActivityIndicator color={colors.spinner} accessibilityElementsHidden importantForAccessibility="no-hide-descendants" /> : <View accessible={false} style={styles.icon}><View style={styles.lens} /><View style={styles.handle} /></View>}
        </Pressable>
      </View>
      {state.phase === 'initial' || busy ? <View style={styles.examples}>
        <View style={styles.examplesHeader}>
          <Text style={styles.examplesTitle}>Example searches:</Text>
          <Pressable accessibilityRole="button" accessibilityLabel="Attach image" onPress={() => { void attachImage(); }} onFocus={() => setAttachFocused(true)} onBlur={() => setAttachFocused(false)} style={[styles.attach, attachFocused && styles.buttonFocused]}>
            <Text style={styles.attachText}>Attach image</Text>{imageIcon}
          </Pressable>
        </View>
        <ExampleSearch label="The Breakfast Club" style={styles.example} onPress={() => searchFor('The Breakfast Club')} />
        <Text style={styles.example}>Paste your movie list note</Text>
        <Text style={styles.example}>Attach a photo or screenshot of your movie collection</Text>
      </View> : <View style={styles.results}><MovieSearchResults active={active} movies={state.movies} resultSetKey={resultSetKey(state)} /></View>}
    </View>
  </ScrollView>;
}
const createStyles = (colors: ThemeColors) => StyleSheet.create({
  page: { flexGrow: 1, alignItems: 'center', paddingHorizontal: 20, paddingBottom: 40, backgroundColor: colors.background },
  content: { width: '100%', maxWidth: 880 }, headingWrap: { alignSelf: 'center', borderBottomWidth: 2, borderBottomColor: colors.body, marginBottom: 32, paddingBottom: 7 },
  heading: { fontSize: 28, fontWeight: '600', color: colors.heading },
  // No box: one ink underline, gold and 2px on focus, with 1px less padding below so nothing shifts.
  field: { flexDirection: 'row', alignItems: 'center', borderBottomWidth: 1, borderBottomColor: colors.text, borderRadius: 0, paddingHorizontal: 0, paddingTop: 8, paddingBottom: 8, minHeight: 68 },
  focused: { borderBottomWidth: 2, borderBottomColor: colors.focus, paddingBottom: 7 }, input: { ...type.input, flex: 1, minWidth: 0, paddingVertical: 10, paddingHorizontal: 0, color: colors.text, outlineStyle: 'solid', outlineWidth: 0 },
  search: { width: 44, height: 44, borderRadius: 22, alignItems: 'center', justifyContent: 'center', backgroundColor: 'transparent', borderWidth: 2, borderColor: 'transparent', outlineStyle: 'solid', outlineWidth: 0 },
  buttonFocused: { borderColor: colors.focus }, icon: { width: 23, height: 23 }, lens: { width: 16, height: 16, borderWidth: 2, borderColor: colors.icon, borderRadius: 8 }, handle: { position: 'absolute', width: 10, height: 2, backgroundColor: colors.icon, left: 13, top: 17, transform: [{ rotate: '45deg' }] },
  chip: { flexDirection: 'row', alignItems: 'center', gap: 8, backgroundColor: colors.surface, borderRadius: 999, paddingHorizontal: 12, paddingVertical: 6, marginRight: 10 },
  chipText: { ...type.hint, color: colors.secondary },
  imageIcon: { width: 16, height: 14, borderWidth: 1.5, borderColor: colors.icon, borderRadius: 3, overflow: 'hidden' },
  imageSun: { position: 'absolute', width: 4, height: 4, borderRadius: 2, backgroundColor: colors.icon, top: 2, right: 2 },
  imageHill: { position: 'absolute', width: 9, height: 9, borderWidth: 1.5, borderColor: colors.icon, left: 1, top: 7, transform: [{ rotate: '45deg' }] },
  noteIcon: { width: 12, height: 15, borderWidth: 1.5, borderColor: colors.icon, borderRadius: 2, paddingTop: 3, paddingHorizontal: 2, gap: 2 },
  noteLine: { height: 1.5, backgroundColor: colors.icon },
  noteLineShort: { width: '60%' },
  examplesHeader: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 10 },
  attach: { flexDirection: 'row', alignItems: 'center', gap: 8, paddingHorizontal: 8, paddingVertical: 4, borderRadius: 8, borderWidth: 2, borderColor: 'transparent', outlineStyle: 'solid', outlineWidth: 0 },
  attachText: { ...type.hint, color: colors.secondary },
  // Keeps the × clear of the search icon.
  clear: { marginRight: 6 },
  examples: { marginTop: 24, paddingHorizontal: 12, gap: 10 }, examplesTitle: { ...type.hint, color: colors.hint }, example: { ...type.hint, color: colors.hint }, results: { marginTop: 24, paddingHorizontal: 8 },
});

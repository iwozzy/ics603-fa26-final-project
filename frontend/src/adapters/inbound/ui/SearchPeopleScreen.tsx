import { useRef, useState, type ComponentRef } from 'react';
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { ClearSearchButton } from './ClearSearchButton';
import { ExampleSearch } from './ExampleSearch';
import { SearchResults } from './SearchResults';
import { useSearchPeople } from './useSearchPeople';
import { useThemedStyles, type ThemeColors, useTheme } from './theme';
import { type } from './typography';
import { keyboardFocus } from './keyboardFocus';

const FIELD_ID = 'people-search-field';
const examples = [
  { label: 'Angelina LookingGlass (Actress)', query: 'Angelina LookingGlass' },
  { label: 'Hayao Miyazaki (Director, Writer)', query: 'Hayao Miyazaki' },
  { label: 'Autumn Durald Arkapaw (Cinematographer)', query: 'Autumn Durald Arkapaw' },
];

export default function SearchPeopleScreen({ active = true }: { active?: boolean }) {
  const colors = useTheme();
  const styles = useThemedStyles(createStyles);
  const state = useSearchPeople();
  const input = useRef<ComponentRef<typeof TextInput>>(null);
  const [focused, setFocused] = useState(false);
  const [buttonFocused, setButtonFocused] = useState(false);
  const busy = state.phase === 'loading';
  const duplicate = busy && state.draft.trim() === state.submittedQuery;
  const submit = () => { void state.submit(); if (active) input.current?.focus(); };
  const clear = () => { state.reset(); input.current?.focus(); };
  const searchFor = (query: string) => { void state.searchFor(query); if (active) input.current?.focus(); };
  return <ScrollView style={{ backgroundColor: colors.background }} keyboardShouldPersistTaps="handled" contentContainerStyle={styles.page}>
    <View style={styles.content}>
      <View testID={FIELD_ID} style={[styles.field, focused && styles.focused]}>
        <TextInput ref={input} accessibilityLabel="Search people" placeholder="Search for actors, directors, or creative team to follow" placeholderTextColor={colors.placeholder} value={state.draft} onChangeText={state.setDraft} onFocus={() => setFocused(true)} onBlur={() => setFocused(false)} style={styles.input} returnKeyType="search" blurOnSubmit={false} autoCapitalize="none" onSubmitEditing={event => {
          const native = event.nativeEvent as { isComposing?: boolean; keyCode?: number };
          if (!native.isComposing && native.keyCode !== 229) submit();
        }} />
        {state.draft !== '' ? <ClearSearchButton onPress={clear} style={styles.clear} /> : null}
        <Pressable accessibilityRole="button" accessibilityLabel="Search" aria-busy={busy} accessibilityState={{ busy, disabled: duplicate }} disabled={duplicate} onPress={submit} onFocus={() => setButtonFocused(keyboardFocus())} onBlur={() => setButtonFocused(false)} style={[styles.search, buttonFocused && styles.buttonFocused]}>
          {duplicate ? <ActivityIndicator color={colors.spinner} accessibilityElementsHidden importantForAccessibility="no-hide-descendants" /> : <View accessible={false} style={styles.icon}><View style={styles.lens} /><View style={styles.handle} /></View>}
        </Pressable>
      </View>
      {state.phase === 'initial' || busy ? <View style={styles.examples}>
        <Text style={styles.examplesTitle}>Example searches:</Text>
        {examples.map(example => <ExampleSearch key={example.label} label={example.label} style={styles.example} onPress={() => searchFor(example.query)} />)}
      </View> : <View style={styles.results}><SearchResults active={active} people={state.people} resultSetKey={state.submittedQuery} /></View>}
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
  // Keeps the × clear of the search icon.
  clear: { marginRight: 6 },
  examples: { marginTop: 24, paddingHorizontal: 12, gap: 10 }, examplesTitle: { ...type.hint, color: colors.hint, marginBottom: 10 }, example: { ...type.hint, color: colors.hint }, results: { marginTop: 24, paddingHorizontal: 8 },
});

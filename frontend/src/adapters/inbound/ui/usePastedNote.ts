import { useEffect, useLayoutEffect, useRef, type RefObject } from 'react';
import { Platform } from 'react-native';
import { pastedNote } from '../../../domain/search';

interface PasteTarget {
  addEventListener(type: 'paste', listener: (event: ClipboardEvent) => void): void;
  removeEventListener(type: 'paste', listener: (event: ClipboardEvent) => void): void;
}

/**
 * On the web, turns a paste into the input that is long enough to be a note into `onNote`
 * instead of text. React Native's text field has no paste event, so natively a long paste stays
 * text (and still searches as a note).
 */
export function usePastedNote(input: RefObject<unknown>, onNote: (note: string) => void): void {
  const latest = useRef(onNote);
  useLayoutEffect(() => { latest.current = onNote; });
  useEffect(() => {
    // RN Web host refs are DOM nodes.
    const node = input.current as Partial<PasteTarget> | null;
    if (Platform.OS !== 'web' || typeof node?.addEventListener !== 'function') return;
    const target = node as PasteTarget;
    const paste = (event: ClipboardEvent) => {
      const note = pastedNote(event.clipboardData?.getData('text/plain') ?? '');
      if (note === null) return;
      event.preventDefault();
      latest.current(note);
    };
    target.addEventListener('paste', paste);
    return () => target.removeEventListener('paste', paste);
  }, [input]);
}

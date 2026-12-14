import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ComponentRef, type ReactNode } from 'react';
import { useFocusEffect } from 'expo-router';
import { Platform, View } from 'react-native';
import { RevealActionRow, type RevealAction } from './RevealActionRow';

interface Props<T> {
  active?: boolean;
  selectionMode?: 'results' | 'membership';
  items: readonly T[];
  resultSetKey: string;
  rowIdFor(item: T, position: number): string;
  testIdFor(item: T, position: number): string;
  actionsFor(item: T): readonly RevealAction[];
  renderContent(item: T, actionGroup: ReactNode, revealed: boolean): ReactNode;
  /** Whether activating this action removes its item's row, so keyboard focus must be restored. */
  restoreFocusAfter?(item: T, action: RevealAction): boolean;
}
/** Owns touch selection, outside-tap dismissal and focus restoration for reveal rows. */
export function RevealActionList<T>({ active = true, selectionMode = 'results', items, resultSetKey, rowIdFor, testIdFor, actionsFor, renderContent, restoreFocusAfter }: Props<T>) {
  const [selection, setSelection] = useState<{ items: readonly T[]; key: string; rowId: string } | null>(null);
  const selectionMatches = active && selection?.key === resultSetKey && (selectionMode === 'membership' || selection.items === items);
  const selected = selectionMatches && items.some((item, position) => rowIdFor(item, position) === selection.rowId) ? selection.rowId : null;
  if (selection && selected === null) setSelection(null);
  const root = useRef<ComponentRef<typeof View>>(null);
  const restoration = useRef<{ rowId: string; key: string; fallback: HTMLElement } | null>(null);
  const keyboard = useRef(true);
  useFocusEffect(useCallback(() => () => { setSelection(null); restoration.current = null; }, []));
  useEffect(() => {
    if (!active) { restoration.current = null; return; }
    if (Platform.OS !== 'web' || typeof document === 'undefined') return;
    const pointer = (event: PointerEvent) => {
      keyboard.current = false;
      restoration.current = null;
      if (event.pointerType !== 'touch' && event.pointerType !== 'pen') return;
      const container = root.current as unknown as HTMLElement | null;
      const target = event.target;
      if (!(target instanceof Element) || !container?.contains(target) || target.closest('[data-reveal-row]')?.getAttribute('data-reveal-row') !== selected) setSelection(null);
    };
    const keydown = () => { keyboard.current = true; restoration.current = null; };
    const focus = (event: FocusEvent) => {
      if (restoration.current && event.target !== restoration.current.fallback) restoration.current = null;
    };
    document.addEventListener('pointerdown', pointer, true);
    document.addEventListener('keydown', keydown, true);
    document.addEventListener('focusin', focus, true);
    return () => {
      document.removeEventListener('pointerdown', pointer, true);
      document.removeEventListener('keydown', keydown, true);
      document.removeEventListener('focusin', focus, true);
    };
  }, [selected, active]);
  useLayoutEffect(() => {
    const token = restoration.current;
    if (!active || !token || Platform.OS !== 'web' || typeof document === 'undefined') return;
    if (token.key !== resultSetKey || document.activeElement !== token.fallback) { restoration.current = null; return; }
    const row = Array.from(token.fallback.querySelectorAll<HTMLElement>('[data-reveal-row]')).find(node => node.getAttribute('data-reveal-row') === token.rowId);
    const action = row?.querySelector<HTMLElement>('[role="button"]');
    if (action) { restoration.current = null; action.focus(); }
  }, [items, resultSetKey, active]);
  const activate = (item: T, rowId: string, action: RevealAction & { kind: 'button' }) => {
    if (!active) return;
    if (Platform.OS === 'web' && typeof document !== 'undefined' && keyboard.current && restoreFocusAfter?.(item, action)) {
      const container = root.current as unknown as HTMLElement | null;
      const focused = document.activeElement;
      if (container && focused instanceof Element && container.contains(focused) && focused.closest('[data-reveal-row]')?.getAttribute('data-reveal-row') === rowId) {
        restoration.current = { rowId, key: resultSetKey, fallback: container };
        container.focus();
      }
    }
    action.onActivate();
  };
  return <View ref={root} tabIndex={-1}>{items.map((item, position) => {
    const rowId = rowIdFor(item, position);
    const actions = actionsFor(item).map((action): RevealAction => action.kind === 'button'
      ? { ...action, onActivate: () => activate(item, rowId, action) } : action);
    return <View key={rowId} testID={testIdFor(item, position)}>
      <RevealActionRow active={active} rowId={rowId} actions={actions} touchSelected={selected === rowId}
        onTouchSelect={id => setSelection(selected === id ? null : { items, key: resultSetKey, rowId: id })}>
        {(group, revealed) => renderContent(item, group, revealed)}
      </RevealActionRow>
    </View>;
  })}</View>;
}

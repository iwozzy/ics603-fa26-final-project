import { useEffect, useLayoutEffect, useRef, useState, type ComponentRef, type ReactNode, type PointerEvent as ReactPointerEvent } from 'react';
import { Platform, Pressable, View } from 'react-native';
import { accessibleName, PillLabel, usePillStyles, type PillTone } from './Pill';

/** Labels carry no check mark: the pill adds the ✓ for done tones and statuses. */
export type RevealAction =
  | { readonly kind: 'button'; readonly label: string; readonly tone: PillTone; onActivate(): void }
  | { readonly kind: 'status'; readonly label: string };

interface Props {
  active?: boolean;
  rowId: string;
  actions: readonly RevealAction[];
  touchSelected: boolean;
  onTouchSelect(rowId: string): void;
  /** Renders the row content around the action group; revealed says whether its actions show. */
  children(actionGroup: ReactNode, revealed: boolean): ReactNode;
}
/** A row whose actions reveal together on hover, keyboard focus, or a touch tap; a second tap on the row hides them. */
export function RevealActionRow({ active = true, rowId, actions, touchSelected, onTouchSelect, children }: Props) {
  const pill = usePillStyles();
  const [hovered, setHovered] = useState(false);
  const [focusedIndex, setFocusedIndex] = useState<number | null>(null);
  const focused = focusedIndex !== null;
  if (!active && (hovered || focused)) { setHovered(false); setFocusedIndex(null); }
  const modality = useRef<'mouse' | 'keyboard' | 'touch'>('keyboard');
  const gesture = useRef<{ x: number; y: number; id: number; moved: boolean } | null>(null);
  const touchActivation = useRef(false);
  const actionTap = useRef(false);
  const actionRefs = useRef<(ComponentRef<typeof Pressable> | null)[]>([]);
  const shape = actions.map(action => action.kind + ':' + action.label + ':' + (action.kind === 'button' ? action.tone : '')).join('|');
  useLayoutEffect(() => {
    if (!active || Platform.OS !== 'web' || typeof document === 'undefined' || modality.current === 'touch') return;
    // RN web changes the host from button to status div. Removal loses DOM
    // focus without a blur event; transfer only if focus has fallen to body.
    const node = focusedIndex === null ? null : actionRefs.current[focusedIndex] as unknown as HTMLElement | null;
    if (node && document.activeElement === document.body) node.focus();
  }, [shape, focusedIndex, active]);
  useEffect(() => {
    if (!active) { gesture.current = null; touchActivation.current = false; return; }
    if (Platform.OS !== 'web' || typeof document === 'undefined') return;
    const touch = (event: PointerEvent) => {
      if (event.pointerType === 'touch' || event.pointerType === 'pen') { modality.current = 'touch'; setHovered(false); setFocusedIndex(null); }
    };
    const keyboard = () => { modality.current = 'keyboard'; };
    document.addEventListener('pointerdown', touch, true); document.addEventListener('keydown', keyboard, true);
    return () => { document.removeEventListener('pointerdown', touch, true); document.removeEventListener('keydown', keyboard, true); };
  }, [active]);
  const revealed = active && (hovered || focused || touchSelected);
  const revealStyle = { opacity: revealed ? 1 : 0, pointerEvents: revealed ? 'auto' as const : 'none' as const };
  // A revealed action marks the pointer-up as its own, so the row does not treat it as a tap on the row.
  const markActionTap = revealed ? () => { actionTap.current = true; } : undefined;
  const focusHandlers = (index: number) => ({
    onFocus: () => setFocusedIndex(modality.current === 'keyboard' ? index : null),
    onBlur: () => setFocusedIndex(current => current === index ? null : current),
  });
  const group = actions.length === 0 ? null : <View style={groupStyle}>{actions.map((action, index) => {
    const ref = (node: ComponentRef<typeof Pressable> | null) => { actionRefs.current[index] = node; };
    const keyboardFocused = focusedIndex === index;
    if (action.kind === 'status') {
      return <Pressable key={index} ref={ref} role="status" accessibilityLabel={accessibleName(action.label, 'status')} {...focusHandlers(index)} onPointerUp={markActionTap} style={[pill.hit, revealStyle]}>
        <View testID="pill" style={[pill.status, keyboardFocused && pill.statusFocused]}><PillLabel label={action.label} tone="status" /></View>
      </Pressable>;
    }
    return <Pressable key={index} ref={ref} accessibilityRole="button" accessibilityLabel={accessibleName(action.label, action.tone)} {...focusHandlers(index)} onPointerUp={markActionTap}
      onPress={() => {
        if (!active) return;
        if (modality.current === 'touch' && !touchActivation.current) return;
        touchActivation.current = false;
        action.onActivate();
      }} style={[pill.hit, revealStyle]}>
      <View testID="pill" style={[pill.pill(action.tone), keyboardFocused && pill.focused]}><PillLabel label={action.label} tone={action.tone} /></View>
    </Pressable>;
  })}</View>;
  const content = children(group, revealed);
  if (Platform.OS !== 'web') return <Pressable onPress={() => onTouchSelect(rowId)}>{content}</Pressable>;
  const down = (event: ReactPointerEvent<HTMLDivElement>) => {
    actionTap.current = false;
    if (!active) return;
    modality.current = (event.pointerType === 'touch' || event.pointerType === 'pen') ? 'touch' : 'mouse';
    setFocusedIndex(null);
    if (event.pointerType === 'touch' || event.pointerType === 'pen') {
      setHovered(false);
      gesture.current = { x: event.clientX, y: event.clientY, id: event.pointerId, moved: false };
      touchActivation.current = touchSelected;
    }
  };
  return <div data-reveal-row={rowId} onPointerEnter={event => { if (active && event.pointerType === 'mouse') { modality.current = 'mouse'; setHovered(true); } }}
    onPointerLeave={() => setHovered(false)} onPointerDown={down}
    onPointerMove={event => {
      if (active && event.pointerType === 'mouse') { modality.current = 'mouse'; setHovered(true); }
      const current = gesture.current;
      if (current && (Math.abs(event.clientX - current.x) > 10 || Math.abs(event.clientY - current.y) > 10)) { current.moved = true; touchActivation.current = false; }
    }}
    onPointerCancel={() => { gesture.current = null; touchActivation.current = false; }}
    onPointerUp={event => {
      if (!active) return;
      const current = gesture.current; gesture.current = null;
      const onAction = actionTap.current; actionTap.current = false;
      if (!onAction && (event.pointerType === 'touch' || event.pointerType === 'pen') && current && current.id === event.pointerId && !current.moved) onTouchSelect(rowId);
    }}>{content}</div>;
}
const groupStyle = { flexDirection: 'row', alignItems: 'center', gap: 8 } as const;

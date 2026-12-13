import type { ReactNode } from 'react';
import { clearOf, useTheme } from './theme';

/** Width of the fade from the row's content into the page background behind the actions. */
const FADE = 48;

/**
 * Holds a row's action group over the row's right edge. The row's content fades into the page
 * background over 48 px, then the background is solid under the buttons.
 * The backdrop itself never takes pointer events: the buttons switch their own between auto and
 * none as they reveal, so the fade never swallows presses or hover on the text beneath it.
 */
export function ActionBackdrop({ revealed, children }: { revealed: boolean; children: ReactNode }) {
  const colors = useTheme();
  return <div data-testid="action-backdrop" style={{
    position: 'absolute', top: 0, bottom: 0, right: 0,
    display: 'flex', flexDirection: 'row', alignItems: 'center', paddingLeft: FADE + 8,
    backgroundImage: `linear-gradient(to right, ${clearOf(colors.background)}, ${colors.background} ${FADE}px)`,
    pointerEvents: 'none', opacity: revealed ? 1 : 0,
  }}>{children}</div>;
}

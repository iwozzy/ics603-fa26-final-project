import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { dark, light } from './theme';

// public/index.html paints before the bundle runs; it must stay in step with theme.ts.
const html = readFileSync(join(__dirname, '../../../../public/index.html'), 'utf8');
const [, lightCss, darkCss] = html.match(/<style id="browser-theme">([\s\S]*?)@media \(prefers-color-scheme: dark\)([\s\S]*?)<\/style>/)!;

test('page backgrounds match the theme in both schemes', () => {
  expect(lightCss).toContain('background-color: ' + light.background);
  expect(darkCss).toContain('background-color: ' + dark.background);
});

test('the browser theme-color matches the page background in both schemes', () => {
  expect(html).toContain(`<meta name="theme-color" content="${light.background}" media="(prefers-color-scheme: light)" />`);
  expect(html).toContain(`<meta name="theme-color" content="${dark.background}" media="(prefers-color-scheme: dark)" />`);
});

// :where() gives the rule zero specificity, so a control that draws its own focus (a solid 0px outline) still wins.
test('any focus ring the app does not draw itself is gold, in both schemes', () => {
  expect(lightCss).toMatch(new RegExp(':where\\(:focus-visible\\)\\s*\\{[^}]*outline: 2px solid ' + light.focus));
  expect(darkCss).toMatch(new RegExp(':where\\(:focus-visible\\)\\s*\\{[^}]*outline: 2px solid ' + dark.focus));
});

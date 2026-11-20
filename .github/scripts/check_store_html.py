"""Fail when a store page (`static/description/index.html`) uses markup that apps.odoo.com strips or garbles.

The store runs the page through Odoo's HTML sanitizer (`odoo/tools/mail.py`, `_Cleaner._style_whitelist`): every
inline CSS property outside that list is dropped, so `flex`, `gap`, `align-items`, `background`, `box-shadow`,
`position`, `overflow` and `border-left` silently vanish and the layout breaks (hidden text leaks over the banner,
white-on-dark text goes invisible). `<style>` and `<script>` are killed. Named entities outside HTML 4 (`&dstrok;`)
are shown literally."""
import html.entities
import re
import sys
from pathlib import Path

# Copy of _Cleaner._style_whitelist in odoo/tools/mail.py (19.0 and 20.0 are the same).
WHITELIST = {
    'font-size', 'font-family', 'font-weight', 'font-style', 'background-color', 'color', 'text-align',
    'line-height', 'letter-spacing', 'text-transform', 'text-decoration', 'opacity',
    'float', 'vertical-align', 'display', 'object-fit', 'direction',
    'padding', 'padding-top', 'padding-left', 'padding-bottom', 'padding-right',
    'margin', 'margin-top', 'margin-left', 'margin-bottom', 'margin-right',
    'white-space',
    'background-image', 'background-position', 'background-size', 'background-repeat', 'background-origin',
    'border', 'border-color', 'border-radius', 'border-style', 'border-width', 'border-top', 'border-bottom',
    'height', 'width', 'max-width', 'min-width', 'min-height',
    'border-collapse', 'border-spacing', 'caption-side', 'empty-cells', 'table-layout',
} | {f'border-{side}-{attr}' for side in ('top', 'bottom', 'left', 'right')
     for attr in ('style', 'color', 'width', 'left-radius', 'right-radius')}
STYLE = re.compile(r'''([\w-]+)\s*:\s*((?:[^;"']|"[^";]*"|'[^';]*')+)''')

bad = []
for page in sorted(Path('.').glob('*/static/description/index.html')):
    text = page.read_text(encoding='utf-8')
    props = {p.lower() for attr in re.findall(r'\sstyle="([^"]*)"', text) for p, _ in STYLE.findall(attr)}
    if props - WHITELIST:
        bad.append(f'{page}: CSS the store strips: {", ".join(sorted(props - WHITELIST))}')
    if re.search(r'<(style|script|link|iframe)\b', text, re.I):
        bad.append(f'{page}: <style>/<script>/<link>/<iframe> are removed by the store')
    entities = {e for e in re.findall(r'&([A-Za-z][A-Za-z0-9]*);', text)} - set(html.entities.name2codepoint) - {'apos'}
    if entities:
        bad.append(f'{page}: entities not in HTML 4 (use a numeric entity): {", ".join(sorted(entities))}')
print('\n'.join(bad) or 'Store pages only use markup the store keeps.')
sys.exit(1 if bad else 0)

"""Fail when a module's version differs between `__manifest__.py`, the `Version:` line of its README.md and the
newest entry of its CHANGELOG.md (CLAUDE.md: every module change bumps all three)."""
import ast
import re
import sys
from pathlib import Path

bad = []
for manifest in sorted(Path('.').glob('*/__manifest__.py')):
    module = manifest.parent
    found = {'manifest': ast.literal_eval(manifest.read_text()).get('version')}
    for name, pattern in (('README.md', r'Version:\s*([\d.]+)'), ('CHANGELOG.md', r'^## ([\d.]+)')):
        if (module / name).exists():  # l10n_vn_bank_list has no CHANGELOG
            hit = re.search(pattern, (module / name).read_text(), re.M)
            found[name] = hit and hit.group(1)
    if len(set(found.values())) > 1:
        bad.append(f'{module.name}: {found}')
print('\n'.join(bad) or 'Module versions agree.')
sys.exit(1 if bad else 0)

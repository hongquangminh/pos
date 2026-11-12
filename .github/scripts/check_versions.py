"""Fail when a module's version differs between `__manifest__.py`, the `Version:` line of its README.md and the
newest entry of its CHANGELOG.md (CLAUDE.md: every module change bumps all three). Also fail when a module that
depends on pos_payment_vn_base has no `BASE_MIN_VERSION` guard in its `__init__.py` or asks for a newer base."""
import ast
import re
import sys
from pathlib import Path


def as_tuple(version):
    return tuple(map(int, version.split('.')))


base_version = ast.literal_eval(Path('pos_payment_vn_base/__manifest__.py').read_text())['version']
bad = []
for manifest in sorted(Path('.').glob('*/__manifest__.py')):
    module = manifest.parent
    data = ast.literal_eval(manifest.read_text())
    found = {'manifest': data.get('version')}
    if 'pos_payment_vn_base' in data.get('depends', []):
        guard = re.search(r"^BASE_MIN_VERSION = '([\d.]+)'", (module / '__init__.py').read_text(), re.M)
        if not guard or as_tuple(guard.group(1)) > as_tuple(base_version):
            bad.append(f'{module.name}: BASE_MIN_VERSION missing or newer than pos_payment_vn_base {base_version}')
    for name, pattern in (('README.md', r'Version:\s*([\d.]+)'), ('CHANGELOG.md', r'^## ([\d.]+)')):
        if (module / name).exists():  # l10n_vn_bank_list has no CHANGELOG
            hit = re.search(pattern, (module / name).read_text(), re.M)
            found[name] = hit and hit.group(1)
    if len(set(found.values())) > 1:
        bad.append(f'{module.name}: {found}')
print('\n'.join(bad) or 'Module versions agree.')
sys.exit(1 if bad else 0)

"""Fail when a module uses another module of this repo that it does not depend on (CI installs all of them in one
database, so an undeclared dependency would pass the tests and break the app when installed alone from the store).
Looks for `odoo.addons.<module>` imports and `<module>.<xml_id>` references in Python, XML and CSV files, and accepts
the module's dependencies and theirs (transitively)."""
import ast
import re
import sys
from pathlib import Path

manifests = {m.parent.name: ast.literal_eval(m.read_text()) for m in Path('.').glob('*/__manifest__.py')}


def allowed(name, seen=()):
    return {name, *(d for dep in manifests[name].get('depends', []) if dep in manifests and dep not in seen
                    for d in allowed(dep, (*seen, name)))}


names = '|'.join(sorted(manifests))
use = re.compile(rf'odoo\.addons\.({names})\b|["\'.]({names})\.[a-z_]')  # import, or `module.xml_id` in a string
bad = []
for module in sorted(manifests):
    ok = allowed(module)
    for path in Path(module).rglob('*'):
        if path.suffix in ('.py', '.xml', '.csv') and path.is_file():
            for hit in use.finditer(path.read_text()):
                used = hit.group(1) or hit.group(2)
                if used not in ok:
                    bad.append(f'{path}: uses {used}, which {module} does not depend on')
print('\n'.join(sorted(set(bad))) or 'Module dependencies cover every cross-module use.')
sys.exit(1 if bad else 0)

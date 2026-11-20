"""Fail when copies of the same helper drift apart.

Each provider ships a POS adapter and a website provider as separate apps, so both carry their own `utils.py`. The
static VietQR helpers of SePay and Casso live once in `pos_payment_vn_base/vietqr.py` (the POS adapters depend on
the base) and are copied by the two website providers, which must not depend on it. Only names present in both
files are compared, ignoring docstrings and comments, so a helper that exists on one side only is fine.
"""
import ast
import sys
from pathlib import Path

PROVIDERS = ('casso', 'momo', 'payos', 'sepay', 'vnpay', 'zalopay')
VIETQR = ('CODE_LENGTH', 'CODE_ALPHABET', 'crc16_ccitt', '_tlv', 'build_vietqr', 'new_code', 'normalize', 'find_codes')
# (label, files, only these names or None for every name the files share)
GROUPS = [(f'{p} POS/website', [f'pos_payment_vn_{p}/utils.py', f'payment_vn_{p}/utils.py'], None) for p in PROVIDERS]
VIETQR_FILES = ['pos_payment_vn_base/vietqr.py', 'payment_vn_sepay/utils.py', 'payment_vn_casso/utils.py']
GROUPS.append(('VietQR helpers', VIETQR_FILES, VIETQR))


def definitions(path):
    """{name: normalised source} of the top-level functions and constants of a module."""
    found = {}
    for node in ast.parse(Path(path).read_text()).body:
        if isinstance(node, ast.FunctionDef):
            if node.body and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant):
                node.body = node.body[1:] or [ast.Pass()]  # drop the docstring
            found[node.name] = ast.dump(node)
        elif isinstance(node, ast.Assign) and all(isinstance(t, ast.Name) for t in node.targets):
            found.update({t.id: ast.dump(node.value) for t in node.targets})
    return found


def main():
    failures = []
    # The checkout test helper and its browser tour are copied verbatim into every website provider (they must not
    # depend on each other).
    for name in ('tests/website_checkout.py', 'static/tests/tours/vn_checkout_tour.js'):
        copies = {f: Path(f).read_bytes() for f in (f'payment_vn_{p}/{name}' for p in PROVIDERS)}
        if len(set(copies.values())) > 1:
            failures.append(f"{name} differs between {', '.join(copies)}")
    for label, files, only in GROUPS:
        copies = {f: definitions(f) for f in files if Path(f).exists()}
        names = set.intersection(*(set(d) for d in copies.values())) if len(copies) > 1 else set()
        for name in sorted(names if only is None else names & set(only)):
            if len({d[name] for d in copies.values()}) > 1:
                failures.append(f"{label}: `{name}` differs between {', '.join(copies)}")
    print('\n'.join(failures) or 'utils copies are in sync')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())

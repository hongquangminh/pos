#!/usr/bin/env bash
# Run from the repo checkout on the VPS (deploy.sh cd's there), as UPDATE_CMD. One Odoo run that installs the repo's
# modules that are not installed yet (-i) and updates those that are (-u), so adding a module needs no config change.
# Env: ODOO_PYTHON ODOO_BIN ODOO_CONF ODOO_DB
# shortcut: installs every new module of the repo, including on production; add an exclude list if that becomes unwanted.
set -euo pipefail
: "${ODOO_PYTHON:?}" "${ODOO_BIN:?}" "${ODOO_CONF:?}" "${ODOO_DB:?}"
bin=("${ODOO_PYTHON/#\~/$HOME}" "${ODOO_BIN/#\~/$HOME}")
opts=(-c "${ODOO_CONF/#\~/$HOME}" -d "$ODOO_DB" --no-http)

# Same rule as ci.yml: every directory with a manifest is a module.
mods=$(find . -maxdepth 2 -name __manifest__.py -printf '%h\n' | xargs -n1 basename | sort | paste -sd,)

# Ask the DB which of them are installed. -i on an installed module would reload it in init mode, so keep the lists disjoint.
code="print('INSTALLED=' + ','.join(env['ir.module.module'].search([('state', '=', 'installed'), ('name', 'in', '$mods'.split(','))]).mapped('name')))"
# `shell` must come right after odoo-bin: a leading option makes odoo-bin run the server instead.
out=$("${bin[@]}" shell "${opts[@]}" <<<"$code") || exit 1
line=$(printf '%s\n' "$out" | grep -o 'INSTALLED=[a-z0-9_,]*' | tail -1) || { echo "cannot read installed modules" >&2; exit 1; }
installed=${line#INSTALLED=}
new=$(comm -23 <(tr , '\n' <<<"$mods" | sort) <(tr , '\n' <<<"$installed" | sort) | paste -sd,)

args=()
[ -n "$new" ] && args+=(-i "$new")
[ -n "$installed" ] && args+=(-u "$installed")
echo "odoo-update: install [$new] update [$installed]" >&2
exec "${bin[@]}" "${opts[@]}" "${args[@]}" --stop-after-init

#!/usr/bin/env bash
# Run from the repo checkout on the VPS (deploy.sh cd's there), as UPDATE_CMD. One Odoo run that installs the repo's
# modules that are not installed yet (-i) and updates those that are (-u), so adding a module needs no config change.
# Env: ODOO_PYTHON ODOO_BIN ODOO_CONF ODOO_DB
# shortcut: installs every new module of the repo, including on production; add an exclude list if that becomes unwanted.
set -euo pipefail
: "${ODOO_PYTHON:?}" "${ODOO_BIN:?}" "${ODOO_CONF:?}" "${ODOO_DB:?}"
bin=("${ODOO_PYTHON/#\~/$HOME}" "${ODOO_BIN/#\~/$HOME}")
opts=(-c "${ODOO_CONF/#\~/$HOME}" -d "$ODOO_DB" --no-http)

# Same rule as ci.yml: every directory with a manifest is a module...
all=$(find . -maxdepth 2 -name __manifest__.py -printf '%h\n' | xargs -n1 basename | sort)
# ...except those whose manifest says 'installable': False. Odoo skips those at load and an -i/-u on them does nothing.
off=$(grep -l "^[[:space:]]*'installable': False" ./*/__manifest__.py 2>/dev/null | xargs -r -n1 dirname | xargs -r -n1 basename | sort || true)
mods=$(comm -23 <(printf '%s\n' "$all") <(printf '%s\n' "$off") | paste -sd,)
off=$(paste -sd, <<<"$off")

# Ask the DB which of them are installed. -i on an installed module would reload it in init mode, so keep the lists disjoint.
# STALE: modules the repo now marks not installable but that are still installed in this DB (the flag was set after
# they were installed). Odoo no longer loads them, but their views stay active and point at fields that no longer
# exist, so forms break, and an -u on them leaves them in `to upgrade`.
code="Mod = env['ir.module.module']
print('INSTALLED=' + ','.join(Mod.search([('state', '=', 'installed'), ('name', 'in', '$mods'.split(','))]).mapped('name')))
print('STALE=' + ','.join(Mod.search([('state', 'in', ('installed', 'to upgrade')), ('name', 'in', '$off'.split(','))]).mapped('name')))"
# `shell` must come right after odoo-bin: a leading option makes odoo-bin run the server instead.
out=$("${bin[@]}" shell "${opts[@]}" <<<"$code") || exit 1
line=$(printf '%s\n' "$out" | grep -o 'INSTALLED=[a-z0-9_,]*' | tail -1) || { echo "cannot read installed modules" >&2; exit 1; }
installed=${line#INSTALLED=}
stale=$(printf '%s\n' "$out" | grep -o 'STALE=[a-z0-9_,]*' | tail -1)
stale=${stale#STALE=}
new=$(comm -23 <(tr , '\n' <<<"$mods" | sort) <(tr , '\n' <<<"$installed" | sort) | paste -sd,)

if [ -n "$stale" ]; then
    # Uninstall them with their code loaded (their uninstall hook and fields need it): from a copy whose flag is
    # true, put first in the addons path so it shadows the repo's copy. Data of these modules is deleted.
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    for m in ${stale//,/ }; do
        cp -r "./$m" "$tmp/$m"
        sed -i "s/^\([[:space:]]*\)'installable': False/\1'installable': True/" "$tmp/$m/__manifest__.py"
    done
    paths=$("${bin[@]}" shell "${opts[@]}" <<<"from odoo.tools import config; print('ADDONS=' + ','.join(config['addons_path']))" \
        | grep -o 'ADDONS=.*' | tail -1) || { echo "cannot read addons_path" >&2; exit 1; }
    echo "odoo-update: uninstall not installable [$stale]" >&2
    "${bin[@]}" shell "${opts[@]}" --addons-path="$tmp,${paths#ADDONS=}" <<<"mods = env['ir.module.module'].search([('name', 'in', '$stale'.split(','))])
mods.button_immediate_uninstall()
env.cr.commit()
print('LEFT=' + ','.join(env['ir.module.module'].search([('name', 'in', '$stale'.split(',')), ('state', '!=', 'uninstalled')]).mapped('name')))" \
        | grep -qx 'LEFT=' || { echo "odoo-update: uninstall of [$stale] failed" >&2; exit 1; }
fi

args=()
[ -n "$new" ] && args+=(-i "$new")
[ -n "$installed" ] && args+=(-u "$installed")
echo "odoo-update: install [$new] update [$installed]" >&2
exec "${bin[@]}" "${opts[@]}" "${args[@]}" --stop-after-init

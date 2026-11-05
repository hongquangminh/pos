#!/usr/bin/env bash
# Runs on the VPS. Args: <addons_dir> <sha> <update_cmd> [<odoo_python>]
# Checks out the exact commit, installs requirements.txt into odoo_python's environment (if given),
# runs the update command, rolls back the code if it fails.
set -euo pipefail
dir=$1 sha=$2 update_cmd=$3 odoo_python=${4:-}

cd "${dir/#\~/$HOME}" # ADDONS_DIR may start with ~
prev=$(git rev-parse HEAD)
git fetch --quiet origin
git checkout --quiet --detach "$sha"

if [ -n "$odoo_python" ] && [ -f requirements.txt ]; then
    "${odoo_python/#\~/$HOME}" -m pip install --quiet -r requirements.txt </dev/null
fi

# </dev/null: the script itself arrives on stdin, a command that reads stdin would eat it.
if ! bash -c "$update_cmd" </dev/null; then
    echo "update failed, restoring $prev" >&2
    git checkout --quiet --detach "$prev"
    bash -c "$update_cmd" </dev/null || true
    exit 1
fi
echo "deployed $sha (was $prev)"

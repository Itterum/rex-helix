#!/bin/sh
set -eu

repo=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
bin="$HOME/.local/bin"
mkdir -p "$bin"
if [ -e "$bin/rex-helix" ] && [ ! -L "$bin/rex-helix" ]; then
    printf '%s\n' "Refusing to replace existing file: $bin/rex-helix" >&2
    exit 1
fi
chmod +x "$repo/rex_helix.py"
ln -sfn "$repo/rex_helix.py" "$bin/rex-helix"
printf '%s\n' 'Installed: rex-helix .' 'Ensure ~/.local/bin is on PATH; keep this checkout on disk.'

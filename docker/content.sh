#!/usr/bin/env bash
# Collects what art-console provides (the fonts, games, Meet and the owner page) into content/,
# which is copied over the system's files. art-console is expected beside this folder.
set -euo pipefail
cd "$(dirname "$0")/.."
from="${ART_CONSOLE:-../art-console}"
to=content/usr/share/art-console
game=name-that-xcopy
[[ -f $from/build/$game/$game/works.json ]] || { echo "name that xcopy is not built. In art-console: uv run tools/build_name_that_xcopy.py" >&2; exit 1; }
rm -rf "$to/games" # so a game that was removed or renamed goes
"$from/tools/content.sh" "$to"
rsync -rt --delete --exclude .DS_Store "$from/build/$game/$game" "$to/games/"
rsync -rt --delete licenses "$to/"
# The page links to this repository as it was
git describe --always --abbrev=40 --exclude "*" --dirty=+ >"$to/licenses/commit"
du -sh content

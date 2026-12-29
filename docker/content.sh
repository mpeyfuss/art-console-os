#!/usr/bin/env bash
# Collects what art-console provides (the fonts, games, Meet and the owner page) into content/,
# which is copied over the system's files. art-console is expected beside this folder.
set -euo pipefail
cd "$(dirname "$0")/.."
from="${ART_CONSOLE:-../art-console}"
to=content/usr/share/art-console
game=name-that-xcopy
[[ -f $from/build/$game/$game/works.json ]] || { echo "name that xcopy is not built. In art-console: uv run tools/build_name_that_xcopy.py" >&2; exit 1; }
"$from/tools/build_page.py"
rm -rf "$to/games" # so a game that was removed or renamed goes
mkdir -p "$to/page" "$to/games/meet/fonts" "$to/fonts"
copy() { rsync -rt --delete --exclude .DS_Store --exclude __pycache__ "$@"; }
copy --exclude /version "$from/build/page/" "$to/page/"
{
	git -C "$from" describe --tags --match 'v[0-9]*' --dirty=+ | sed 's/^v//'
	git -C "$from" log -1 --format=%ct
} >"$to/page/version"
copy "$from/fonts/" "$to/fonts/"
copy "$from/build/$game/$game" "$to/games/"
cp "$from/games/$game/name that xcopy.pygame" "$from"/games/meet/*.pygame "$to/games/"
copy --exclude /fonts/ --exclude /you.png "$from/games/meet/meet/" "$to/games/meet/"
cp "$from"/fonts/{HostGrotesk-SemiBold,HostGrotesk-Regular,GeistMono-Regular}.ttf "$to/games/meet/fonts/"
du -sh content

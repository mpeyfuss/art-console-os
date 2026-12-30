#!/usr/bin/env bash
# Collects the licenses of the programs in the system, and the source we have to offer with them.
# Run it after changing a program, its version or its patches, then commit licenses/.
#
#   docker/licenses.sh           licenses/, for the console, and out/ID.tar, the source
#   docker/licenses.sh publish   uploads out/ID.tar to a release on GitHub, where consoles link to
#
# It takes about 5 minutes, and needs docker/build.sh to have been run.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ${1:-} == publish ]]; then
	id="$(python3 -c 'import json; print(json.load(open("licenses/system.json"))["source"].rsplit("/", 1)[1])')"
	[[ -f out/$id.tar ]] || { echo "out/$id.tar is missing. Run docker/licenses.sh first." >&2; exit 1; }
	exec gh release create "$id" "out/$id.tar" --repo mpeyfuss/art-console-os --target "$(git rev-parse HEAD)" --latest=false \
		--title "$id" --notes "The source of the programs in the Art Console's system, with our patches. The scripts that build it are in this repository."
fi
docker build -q -t art-console-os docker >/dev/null
mkdir -p out
docker run --rm --name art-os-licenses -v art-console-os:/work -v "$PWD:/src:ro" -v "$PWD/out:/out" art-console-os bash -euc '
	cd /work/os
	br() { # FOLDER TARGETS: in a folder of its own, so the finished build is not touched
		o=/work/legal/$1; shift
		make -s -C buildroot-2026.08.1 O="$o" BR2_EXTERNAL="$PWD" BR2_DL_DIR="$PWD/dl" "$@"
	}
	collect() { # FOLDER BUILD PACKAGES
		o=/work/legal/$1
		br "$1" olddefconfig >/dev/null
		br "$1" show-info >"$o.json" 2>/dev/null
		key="$(cat "$o.json" "$o/.config" $(find patches board/*/patches -type f | sort) | sha256sum)"
		[ "$(cat "$o.key" 2>/dev/null)" != "$key" ] || return 0
		rm -rf "$o/legal-info" "$o.key"
		br "$1" legal-info-prepare >"$o.log" 2>&1
		br "$1" $(/src/docker/licenses.py packages "$o.json" "${@:2}" | sed "s/$/-legal-info/") >>"$o.log" 2>&1 || { tail -30 "$o.log"; exit 1; }
		/src/docker/licenses.py crates "$o"
		rm -rf "$o/build" "$o/host" "$o/target" "$o/staging"
		echo "$key" >"$o.key"
	}
	mkdir -p /work/legal/os /work/legal/tc
	cp output/.config /work/legal/os/
	cp output-toolchain/.config /work/legal/tc/
	collect os
	collect tc glibc gcc-final
	rm -rf /out/licenses
	/src/docker/licenses.py write /work/legal /out
'
rm -rf licenses
mv out/licenses licenses
ls -lh out/source-*.tar

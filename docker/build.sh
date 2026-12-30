#!/usr/bin/env bash
# Builds the card image on a Mac, in Docker: out/art-console-sdcard.img.gz, or
# out/art-console-sdcard-release.img.gz for a release. The .json beside it is for release.py.
#
#   docker/build.sh                 build what changed
#   docker/build.sh linux-dirclean  run this Buildroot target first, needed after changing the
#                                   kernel's or U-Boot's settings or patches
#   ART_RELEASE=1 docker/build.sh   the version to sell, with no way to log in
#
# The first build takes hours and about 25 GB, in the Docker volume art-console-os. Mac folders
# ignore upper and lower case, which breaks the kernel's source, so it can't be built in here.
set -euo pipefail
cd "$(dirname "$0")/.."
case "${ART_RELEASE:-}" in
	""|0) ART_RELEASE=; name=art-console-sdcard ;;
	1) name=art-console-sdcard-release ;;
	*) echo "ART_RELEASE must be 1 for production or 0 for development." >&2; exit 1 ;;
esac
docker/content.sh
docker build -q -t art-console-os docker >/dev/null
mkdir -p out
docker run --rm --name art-os-build -e ART_RELEASE="${ART_RELEASE:-}" -e NAME="$name" -e OS="$(git describe --always --abbrev=12 --exclude "*" --dirty=+)" -v art-console-os:/work -v "$PWD:/src:ro" -v "$PWD/out:/out" art-console-os bash -euc '
	rsync -a --delete --exclude "/buildroot-*" --exclude /dl --exclude /output --exclude /output-toolchain \
		--exclude /ccache --exclude /out --exclude /.claude --exclude /CLAUDE.local.md /src/ /work/os/
	cd /work/os
	log=/work/build.log
	br() { make -C buildroot-2026.08.1 O="$PWD/output" BR2_EXTERNAL="$PWD" BR2_DL_DIR="$PWD/dl" "$@"; }
	# Clears the source of big tools that are installed, about 14 GB. Buildroot only needs the
	# dot files beside it, which say it is done.
	tidy() {
		for name in host-llvm-cmake host-llvm host-clang host-libclc host-spirv-tools host-rust-bin \
			host-python-maturin host-cmake host-mesa3d linux-firmware; do
			for dir in output/build/$name-[0-9]*; do
				[ -e "$dir/.stamp_installed" ] || continue
				find "$dir" -mindepth 1 -maxdepth 1 ! -name ".stamp_*" ! -name ".files-list*" ! -name .applied_patches_list -exec rm -rf {} +
			done
		done
	}
	run() { "$@" >>"$log" 2>&1 || { grep -E "^>>>|rror" "$log" | tail -25; tail -40 "$log"; exit 1; }; }
	: >"$log"
	tidy
	# Buildroot copies our files over the last build and never removes any, so a game that was
	# renamed would stay in the image
	rm -rf output/target/usr/share/art-console
	run make config
	br -s show-info 2>/dev/null >/work/info.json
	/src/docker/licenses.py check /work/info.json licenses/system.json || [ -z "$ART_RELEASE" ]
	for target in "$@"; do
		run br "$target"
	done
	# These take over 1 GB for each job, so as many as fit in the memory Docker has
	jobs=$(($(awk "/MemTotal/ { print \$2 }" /proc/meminfo) / 1500000))
	few="BR2_JLEVEL=$((jobs > 1 ? jobs : 1))"
	run br "$few" host-llvm host-clang host-spirv-llvm-translator host-mesa3d
	tidy
	# If something else runs out of memory at full speed, carry on from there with fewer
	make >>"$log" 2>&1 || { echo "Trying again with fewer jobs"; run br "$few"; }
	rm -f "/out/$NAME.json"
	gzip -1 -c output/images/sdcard.img >"/out/$NAME.img.gz.part"
	mv "/out/$NAME.img.gz.part" "/out/$NAME.img.gz"
	page=output/target/usr/share/art-console/page
	printf "{\"version\": \"%s\", \"build\": \"%s\", \"release\": %s, \"os\": \"%s\", \"sha256\": \"%s\"}\n" \
		"$(head -n 1 $page/version)" "$(sed -n s/^BUILD_ID=//p output/target/usr/lib/os-release)" \
		"$(grep -q ^VARIANT_ID=release output/target/usr/lib/os-release && echo true || echo false)" \
		"$OS" \
		"$(sha256sum "/out/$NAME.img.gz" | cut -d" " -f1)" >"/out/$NAME.json"
	cp output/.config /out/config
' build "$@"
cat "out/$name.json"
ls -lh "out/$name.img.gz"

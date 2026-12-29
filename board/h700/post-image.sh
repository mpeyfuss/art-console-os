#!/bin/sh
set -eu

BOARD_DIR="$(dirname "$0")"

# Shown to whoever opens ART-BOOT on a computer. CRLF line endings, for Windows' Notepad.
printf '%s\r\n' \
	'Art Console' \
	'' \
	'bootlog.txt is written here about 15 and 60 seconds after each start.' \
	> "$BINARIES_DIR/README.txt"

GENIMAGE_TMP="$BUILD_DIR/genimage.tmp"
rm -rf "$GENIMAGE_TMP"

genimage \
	--rootpath "$TARGET_DIR" \
	--tmppath "$GENIMAGE_TMP" \
	--inputpath "$BINARIES_DIR" \
	--outputpath "$BINARIES_DIR" \
	--config "$BOARD_DIR/genimage.cfg"

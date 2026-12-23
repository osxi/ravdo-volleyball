#!/bin/sh
# Builds the game for macOS, Windows and Linux into build/dist/: sh tools/build.sh
# The first run downloads Godot's export templates (1.3 GB) and checks them by SHA-512.
set -eu
cd "$(dirname "$0")/.."

GODOT="${GODOT:-godot}"
GODOT_BUILD="4.7.2-stable"
TEMPLATES_SHA512="ca4d71c4d7b81dfc15d1a98baa07534aa95b03fdda78a0075b06672e1648d2e5f40980c9adc28d23e1b92e732ee7bf3461997aa804af74ec2fcd7a93ccb84079"
TEMPLATES_URL="https://github.com/godotengine/godot/releases/download/$GODOT_BUILD/Godot_v${GODOT_BUILD}_export_templates.tpz"
ARCHIVE="build/cache/export_templates-$GODOT_BUILD.tpz"
NAME="ravdo-volleyball"

fail() {
	echo "build.sh: $*" >&2
	exit 1
}

sha512() {
	if command -v sha512sum >/dev/null 2>&1; then sha512sum "$1"; else shasum -a 512 "$1"; fi |
		cut -d ' ' -f 1
}

fetch_templates() {
	[ "$(cat build/templates/.version 2>/dev/null)" = "$GODOT_BUILD" ] && return
	mkdir -p build/cache
	if [ ! -f "$ARCHIVE" ]; then
		echo "Downloading export templates (1.3 GB)"
		curl -fL -o "$ARCHIVE.part" "$TEMPLATES_URL"
		mv "$ARCHIVE.part" "$ARCHIVE"
	fi
	[ "$(sha512 "$ARCHIVE")" = "$TEMPLATES_SHA512" ] || fail "checksum mismatch; delete $ARCHIVE and retry"
	unzip -qoj "$ARCHIVE" templates/macos.zip templates/windows_release_x86_64.exe \
		templates/linux_release.x86_64 -d build/templates
	echo "$GODOT_BUILD" >build/templates/.version
}

# Godot can report a failed export and still exit 0, so check the log and the file too.
export_game() {
	log="build/$1.log"
	"$GODOT" --headless --path . --export-release "$1" "$2" >"$log" 2>&1 || {
		cat "$log" >&2
		fail "$1 export failed"
	}
	if grep -Eq '^(SCRIPT ERROR|ERROR)' "$log" || [ ! -s "$2" ]; then
		cat "$log" >&2
		fail "$1 export failed"
	fi
}

case "$("$GODOT" --version)" in
4.7.2.stable.*) ;;
*) fail "needs Godot 4.7.2; the export templates must match it exactly" ;;
esac

mkdir -p build
touch build/.gdignore
fetch_templates
rm -rf build/dist build/stage
mkdir -p build/dist build/stage
"$GODOT" --headless --path . --import >/dev/null 2>&1
"$GODOT" --headless --path . --script res://tools/notices.gd -- "$PWD/build/stage/THIRD_PARTY_NOTICES.txt" >/dev/null
[ -s build/stage/THIRD_PARTY_NOTICES.txt ] || fail "could not write the license notices"
cp LICENSE build/stage/LICENSE.txt

export_game macOS "build/dist/$NAME-macos.zip"
export_game Windows "build/stage/$NAME.exe"
export_game Linux "build/stage/$NAME.x86_64"
cd build/stage
zip -qj "../dist/$NAME-macos.zip" LICENSE.txt THIRD_PARTY_NOTICES.txt
zip -qj "../dist/$NAME-windows.zip" "$NAME.exe" LICENSE.txt THIRD_PARTY_NOTICES.txt
zip -qj "../dist/$NAME-linux.zip" "$NAME.x86_64" LICENSE.txt THIRD_PARTY_NOTICES.txt
cd ../..
rm -rf build/stage
ls -l build/dist

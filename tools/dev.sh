#!/bin/sh
# Project commands behind .ravdo/ravdo: sh tools/dev.sh setup|format|lint|test|smoke|run|shot|frame
# Adds pinned tools, a fresh Godot import and stricter failures to ravdo's Godot preset script.
# Set GODOT to use a Godot binary that is not on PATH as "godot".
set -eu
cd "$(dirname "$0")/.."

GODOT_SERIES="4.7"
GDUNIT_VERSION="6.2.3"
GDUNIT_SHA256="42dc61721b1b6bc40dac0ff34a71d2b0811ca92109add0b923ad01f96f04abf8"
GDUNIT_URL="https://codeload.github.com/godot-gdunit-labs/gdUnit4/tar.gz/refs/tags/v$GDUNIT_VERSION"

GODOT="${GODOT:-godot}"
export GODOT
PATH="$PWD/.venv/bin:$PATH"
export PATH

fail() {
	echo "dev.sh: $*" >&2
	exit 1
}

preset() {
	sh .ravdo/presets/godot/godot-tool "$@"
}

need_godot() {
	command -v "$GODOT" >/dev/null 2>&1 || fail "Godot $GODOT_SERIES not found; see docs/development.md"
	version="$("$GODOT" --version)"
	case "$version" in
	"$GODOT_SERIES".*) ;;
	*) fail "needs Godot $GODOT_SERIES.x, found $version" ;;
	esac
}

need_gdtoolkit() {
	[ -x .venv/bin/gdlint ] || fail "gdtoolkit is missing; run .ravdo/ravdo setup"
}

need_gdunit() {
	[ "$(cat addons/gdUnit4/.version 2>/dev/null)" = "$GDUNIT_VERSION" ] ||
		fail "GdUnit4 $GDUNIT_VERSION is missing; run .ravdo/ravdo setup"
}

# Runs a command, shows its output, and fails if Godot reported an error but still exited 0.
strict() {
	log="$(mktemp)"
	status=0
	"$@" >"$log" 2>&1 || status=$?
	cat "$log"
	if grep -Eq '^(SCRIPT ERROR|SHADER ERROR|ERROR|USER ERROR|Parse Error)' "$log"; then
		status=1
	fi
	rm -f "$log"
	return "$status"
}

# Godot only learns about new class names and assets when it imports the project.
import_project() {
	mkdir -p reports
	touch reports/.gdignore
	import_log="$(mktemp)"
	if ! strict "$GODOT" --headless --path . --import >"$import_log" 2>&1; then
		cat "$import_log" >&2
		rm -f "$import_log"
		fail "Godot could not import the project"
	fi
	rm -f "$import_log"
}

sha256() {
	if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1"; else shasum -a 256 "$1"; fi |
		cut -d ' ' -f 1
}

setup_gdunit() {
	if (need_gdunit) 2>/dev/null; then
		echo "GdUnit4 $GDUNIT_VERSION already installed"
		return
	fi
	tmp="$(mktemp -d)"
	trap 'rm -rf "$tmp"' EXIT
	curl -fsSL -o "$tmp/gdunit.tgz" "$GDUNIT_URL"
	actual="$(sha256 "$tmp/gdunit.tgz")"
	[ "$actual" = "$GDUNIT_SHA256" ] || fail "GdUnit4 checksum mismatch: $actual"
	tar -xzf "$tmp/gdunit.tgz" -C "$tmp"
	rm -rf addons/gdUnit4
	mkdir -p addons
	mv "$tmp/gdUnit4-$GDUNIT_VERSION/addons/gdUnit4" addons/gdUnit4
	echo "$GDUNIT_VERSION" >addons/gdUnit4/.version
	echo "GdUnit4 $GDUNIT_VERSION installed (checksum verified)"
}

cmd="${1:-}"
[ "$#" -gt 0 ] && shift

case "$cmd" in
setup)
	need_godot
	python3 -m venv .venv
	.venv/bin/python -m pip install --quiet --disable-pip-version-check -r tools/requirements-dev.txt
	setup_gdunit
	import_project
	echo "setup complete"
	;;
format)
	need_gdtoolkit
	preset format "$@"
	;;
lint)
	need_gdtoolkit
	preset lint "$@"
	preset format --check
	;;
test)
	need_godot
	need_gdunit
	import_project
	strict preset test -rd res://reports/gdunit -rc 3 --continue "$@"
	;;
smoke)
	need_godot
	import_project
	strict preset smoke "$@"
	;;
shot)
	need_godot
	import_project
	strict "$GODOT" --path . --fixed-fps 60 --disable-vsync --script res://tools/shot.gd "$@"
	;;
# Draws a window around a picture from shot: frame [source] [output]
frame)
	need_godot
	import_project
	strict "$GODOT" --path . --script res://tools/frame.gd -- "$@"
	;;
run)
	need_godot
	import_project
	preset run "$@"
	;;
*)
	echo "usage: tools/dev.sh setup|format|lint|test|smoke|run|shot|frame [args]" >&2
	exit 2
	;;
esac

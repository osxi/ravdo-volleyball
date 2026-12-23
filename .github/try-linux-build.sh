#!/bin/sh
# Starts the packaged Linux build without a window. Fails if it crashes or reports an error.
set -eu

folder="$(mktemp -d)"
unzip -q build/dist/ravdo-volleyball-linux.zip -d "$folder"
"$folder/ravdo-volleyball.x86_64" --headless --quit-after 120 >"$folder/log" 2>&1 || {
	cat "$folder/log"
	exit 1
}
cat "$folder/log"
if grep -Eq '^(SCRIPT ERROR|ERROR)' "$folder/log"; then exit 1; fi

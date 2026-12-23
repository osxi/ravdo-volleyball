#!/bin/sh
# Installs the pinned Godot on a GitHub Actions Linux runner and checks it by SHA-512.
set -eu

GODOT_BUILD="4.7.2-stable"
GODOT_SHA512="9aa00f7a605200940bce3027a567b782f49bd8e940dd06ae9e987bd65aee1b1467edd56ed84fcdcbdd44354bf613bdbb4e5d2913e925850368e150c59ed54c65"
name="Godot_v${GODOT_BUILD}_linux.x86_64"

cd "$RUNNER_TEMP"
curl -fsSL -o godot.zip "https://github.com/godotengine/godot/releases/download/$GODOT_BUILD/$name.zip"
echo "$GODOT_SHA512  godot.zip" | sha512sum -c -
mkdir -p bin
unzip -q godot.zip
mv "$name" bin/godot
echo "$RUNNER_TEMP/bin" >>"$GITHUB_PATH"

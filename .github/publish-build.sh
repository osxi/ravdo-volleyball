#!/bin/sh
# Replaces the file behind the README's download link with the build of this commit.
# Runs only on GitHub Actions, after the checks passed on main.
set -eu

TAG="latest-build"
FILE="build/dist/ravdo-volleyball-macos.zip"
NOTES="The newest build of main that passed every check, made from commit $GITHUB_SHA.

The app is not signed by a registered developer. If macOS blocks it, open System Settings,
Privacy & Security, and choose Open Anyway."

if gh release view "$TAG" --repo "$GITHUB_REPOSITORY" >/dev/null 2>&1; then
	gh api --silent --method PATCH "repos/$GITHUB_REPOSITORY/git/refs/tags/$TAG" \
		-f sha="$GITHUB_SHA" -F force=true
	gh release edit "$TAG" --repo "$GITHUB_REPOSITORY" --notes "$NOTES"
else
	gh release create "$TAG" --repo "$GITHUB_REPOSITORY" --target "$GITHUB_SHA" --prerelease \
		--title "Latest build" --notes "$NOTES"
fi
gh release upload "$TAG" "$FILE" --repo "$GITHUB_REPOSITORY" --clobber

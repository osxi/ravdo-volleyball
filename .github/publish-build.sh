#!/bin/sh
# Replaces the files behind the README's download links with the build of this commit.
# Runs only on GitHub Actions, after the checks passed on main.
set -eu

TAG="latest-build"
NOTES="The newest build of main that passed every check, made from commit $GITHUB_SHA.

The builds are not signed by a registered developer, so your system may warn you:
- macOS: open System Settings, Privacy & Security, and choose Open Anyway.
- Windows: choose More info, then Run anyway. Nobody has tried this build yet.
- Linux: the checks start this build without a window, but nobody has played it yet."

# Re-running an old workflow must not put an old build behind the "latest" links.
newest="$(gh api "repos/$GITHUB_REPOSITORY/commits/main" --jq .sha)"
if [ "$newest" != "$GITHUB_SHA" ]; then
	echo "main has moved on to $newest; leaving the downloads alone"
	exit 0
fi

if ! gh release view "$TAG" --repo "$GITHUB_REPOSITORY" >/dev/null 2>&1; then
	gh release create "$TAG" --repo "$GITHUB_REPOSITORY" --target "$GITHUB_SHA" --prerelease \
		--title "Latest build" --notes "$NOTES"
fi
# Files first: if an upload fails, the notes and tag do not claim a build that is not there.
gh release upload "$TAG" build/dist/*.zip --repo "$GITHUB_REPOSITORY" --clobber
gh api --silent --method PATCH "repos/$GITHUB_REPOSITORY/git/refs/tags/$TAG" \
	-f sha="$GITHUB_SHA" -F force=true
gh release edit "$TAG" --repo "$GITHUB_REPOSITORY" --notes "$NOTES"

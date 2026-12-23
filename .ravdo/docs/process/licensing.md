# Licensing and provenance

Reading tier: worker reference (on demand).

Third-party material is a deliberate act with a paper trail. The check enforces the trail; it
does not give legal advice and does not choose a license for your project.

Settings live in `ravdo.toml` under `[licensing]`: `licensing.mode`, `licensing.allowlist`,
`licensing.check`, `licensing.registry`, `licensing.credits` and `licensing.third_party`.

## What may come in

Code, assets, fonts, data and dependencies from outside the project land only when:

1. a human decided to add them (workers never add third-party material; they stop and flag
   `needs-decision`),
2. the license is on `licensing.allowlist`,
3. the file is recorded in the registry and credited (below).

`licensing.mode` says how your project ships: `open` (source is public) or `closed` (it is not).
Both modes use the same allowlist; the mode tells readers and reviewers which obligations in the
table matter (for example, attribution text in a shipped binary).

## Allowlist and obligations

The default allowlist is below. Your `ravdo.toml` wins; keep this table in step with it.

| License | Obligation |
| --- | --- |
| MIT | Keep the copyright and permission notice with the material. |
| Apache-2.0 | Keep the license text and any NOTICE file; state significant changes. |
| BSD-2-Clause | Keep the copyright notice and conditions in source and binary distributions. |
| BSD-3-Clause | As BSD-2-Clause, and do not use the author's name to endorse your product. |

Anything not on the allowlist is refused until a human adds it, deliberately, with the obligation
written down here.

## Never allowed

- Copyleft or non-commercial licenses, unless the project allowlists them on purpose.
- Material with no license, an unclear license, or "free for personal use".
- Code copied from other projects, answers or forums without a license you can name.
- Material whose source you cannot give.

## Credits

`CREDITS.md` (`licensing.credits`) lists every registered file by its path, with author and
license. One line each is enough: `- third_party/lib.txt: Example Author, MIT`.

## Registry

Third-party files live under the prefixes in `licensing.third_party` (default `third_party/`).
Each is recorded in `licenses/registry.toml` (`licensing.registry`) as a `[[file]]` table:

```toml
[[file]]
path = "third_party/lib.txt"
source = "https://example.com/lib"
author = "Example Author"
license = "MIT"
date = "2026-01-02"        # when it was added
modification = "none"      # or what was changed
hash = "<sha256 of the file>"
```

## The check

Off by default. Set `check = true` under `[licensing]` and `ravdo check` runs a `licensing` step. It
fails on:

- a field missing from an entry (including `hash`),
- a license not on the allowlist,
- a registered file that is gone, or whose sha256 differs from `hash`,
- a registered file not named in the credits file,
- a file under a `third_party` prefix with no registry entry,
- a `mode` other than `open` or `closed`.

## What ships with a release

The credits file and the license texts the table requires (notices, NOTICE files). Check them
into the release artifact, not only the repository.

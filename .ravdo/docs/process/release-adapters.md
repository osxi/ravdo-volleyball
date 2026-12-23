# Release and publish adapters

Reading tier: worker reference (on demand).

`ravdo release plan <version> <target>` prints a JSON plan and changes no project state.
The bundled `local` adapter describes manual release work; it never publishes, tags,
pushes, edits release files or contacts a service. RV-26 still owns the human decision
to release ravdo. This profile does not grant that approval.

To use another adapter, set the optional selector:

```toml
[release]
adapter = "local" # default; or a name such as "custom", or "./tools/publisher"
```

A name resolves `ravdo-release-<name>` in the project plugin directory, bundled plugins,
then PATH. A path resolves relative to the project root. Missing or invalid selections
fail without fallback. Internal callers use `release.resolve(cfg).call(...)`, the same
host validation and transport as the public command. The bundled optimization calls the
same handler as its executable, `ravdo-release-local`. Doctor reports selection and
executable health without invoking capabilities, planning or publication. A public
`[commands.override] release` replaces the command and owns its authorization policy;
it does not replace internal profile callers.

## Reviewing and authorizing a plan

```sh
.ravdo/ravdo release plan v0.0.0-synthetic synthetic://local > reports/release-plan.json
# A human reviews this exact file and explicitly authorizes publication.
.ravdo/ravdo release publish reports/release-plan.json --authorize-publish
```

The flag asserts explicit human authorization for the exact plan in the file; an agent
must obtain that authorization before supplying it. Selection, configuration, a generated
plan, or authorization for some other plan grants no permission. There is no config key
that automatically approves publication. The local default refuses even an authorized
publish with `unavailable`; a publishing adapter is required to perform effects.

The command sends the approved plan unchanged, without replanning. Approval is a caller
attestation, not an identity or credential system; callers and executable adapters are
trusted code. Do not store credentials in plans or error messages.

## Protocol 1 profile

Use the shared transport in [adapters.md](adapters.md): one process per call, root cwd,
JSON object stdin/stdout, `RAVDO_ROOT`, `RAVDO_PROTOCOL=1`, temporary resolved
`RAVDO_CONFIG`, diagnostics on stderr. No adapter reparses TOML. Each call has a 120-second
timeout with child-group cleanup. Unknown result fields are ignored and preserved.
All verbs take no positional arguments.

| Verb | Input | Successful result |
| --- | --- | --- |
| `capabilities` | `{}` | `{protocol: 1, name: string, verbs: ["capabilities", "plan", "publish"], publishes: boolean}` |
| `plan` | `{version: string, target: string}` | `{plan: {version: string, target: string, actions: [string, ...]}}` |
| `publish` | `{plan: <approved plan>, authorized: true}` | `{version: string, target: string, published: true, summary: string}` |

`publishes` is required. False means plan-only: even an authorized publish must fail
with `unavailable` without effects. It is an ability declaration, never permission.
Version, target, action entries and summary must contain non-whitespace text. Actions
must be a nonempty list. Version and target are opaque strings; adapters may reject
unsupported versions/targets with an actionable error. Plans and publication results
must match the requested version and target. Planning and capabilities are read-only.

Both the host and executable must reject missing, false, or nonboolean `authorized`
before publication effects. The host rejects it before invoking even capabilities.
Executable adapters must validate plans independently. Unknown verbs and invalid inputs
fail without mutation. Exit 1 returns `{error: "actionable explanation", code?: string}`;
unknown verbs use `unsupported-verb`, invalid inputs use `invalid-input`. Normal shared
transport and capability errors also apply.

Publication is non-idempotent and is never automatically retried. Adapters must validate
input and authorization before effects and report success only after completing the
approved actions. Remote effects cannot generally be rolled back: a timeout, transport
failure or invalid result can follow partial or completed publication. Inspect the target
and reconcile before any human-authorized retry; the host promises no atomic transaction
across remote services.

## Synthetic conformance

`ravdo release conformance [name|path]` runs a reusable suite in a disposable scratch
project, selecting the executable through the normal host path even for the bundled
default. `tests/test_release.py` gates the default in process and as an executable, plus
the independent `tests/fixtures/ravdo-release-synthetic` publisher. Shared transport
coverage remains in `tests/test_adapter.py`.

Only run this suite against an adapter reviewed for the synthetic contract: it is not
a network sandbox. It must plan `v0.0.0-synthetic` at `synthetic://local`, publishing only
synthetic local effects in `RAVDO_ROOT`. An authorized plan targeting
`synthetic://failure` must return an actionable failure before effects. A plan-only
adapter refuses both authorized targets. No credentials, real tools or external
publication belong in conformance. Adapters that publish for real need an explicit
synthetic implementation for these targets.

The suite checks read-only planning, host and executable authorization rejection,
authorized success or plan-only refusal, failure, invalid input, result validation,
read-only capabilities and unknown verbs. Tests also prove the suite catches a publisher
that ignores authorization or returns an invalid publication result. This does not
verify a real publishing service, its credentials, remote rollback or a human's approval.

# Worker approval prompts

Reading tier: coordinator and worker reference (on demand).

A worker parked on a tool approval prompt shows as BLOCKED. The coordinator answers it or
escalates it with the exact question, so the human never has to find the pane.

```
.ravdo/ravdo worker approve <agent> [--once|--always|--deny] [--dry-run] [--worktree PATH]
```

It reads the pane through the launcher, prints the parsed prompt (shape, command, reason,
options) and the verdict, then acts. `--worktree` is the worker's checkout (the BLOCKED event
passes it); without it any absolute or `..` path in a command escalates.

| Verdict | No flag | Exit |
| --- | --- | --- |
| allow | answers yes **once** | 0 |
| deny | refuses, then tells the worker what to do differently | 0 |
| escalate | prints `ESCALATE: <agent> asks to run <command> ...`, sends nothing | 3 |

Flags resolve an escalation. `--once` answers yes once and `--deny` refuses with the same
guidance; neither is needed for allow and deny. `--once` and `--always` are refused for a command a
deny rule matches. `--always` ("yes, do not ask again") is refused unless
`[worker.approvals] always = true`; no verdict ever picks it. `--dry-run` prints and sends nothing.
A folder-trust prompt (the RV-95 case) always escalates and rejects every flag: trust belongs to the
human, see [worker folder trust](../../worker/README.md).

## Policy

```toml
[worker.approvals]
# allow = ["git status", ".ravdo/ravdo", "python3 scripts/*"]  # replaces the default allow list
# deny = ["git push", "gh", "curl"]                            # replaces the default deny list
# always = false  # true lets --always answer "yes, do not ask again" (never chosen automatically)
# auto = false    # true lets `worker watch` answer allow and deny verdicts itself
```

A pattern is a command prefix of whitespace-separated words; `*` and `?` match inside a word.
Every simple command in a line (split on `;`, `&&`, `||`, `|`) is judged; one deny denies the line,
any unknown command escalates it, all allowed allows it. Defaults, in `approvals.py`:

- **allow**: `.ravdo/ravdo` (also `./.ravdo/ravdo`), `git add|commit|status|diff|log|show`, `ls`,
  `cat`, `head`, `tail`, `grep`, `wc`, `pwd`, `sed -n`.
- **deny**: `git push|remote|fetch|pull|clone|config|clean`, `git reset --hard`, `gh`, `curl`,
  `wget`, `ssh`, `scp`, `rsync`, `sudo`, package installs (`pip`, `npm`, `npx`, `yarn`, `pnpm`,
  `cargo`, `go`, `gem`, `bundle`, `apt`, `brew`) and `rm -r`, `rm -rf`.
- **deny, built in**: any path (argument, `--opt=path`, redirect target, env value) outside the
  worktree, except `/dev/null`.
- **env prefix** (RV-69): leading `NAME=value` words and `env NAME=value` are stripped, so
  `RAVDO_JOBS=4 .ravdo/ravdo check` matches `.ravdo/ravdo`. Variables that change what runs
  (`PATH`, `LD_*`, `GIT_*`, `HOME`, `SHELL`, `PYTHONPATH`, `NODE_OPTIONS`, ...) escalate.
- **escalate, built in**: `$(...)`, backticks, `${...}`, heredocs, subshells, background `&`,
  unbalanced quotes, `git -C ...` and other git global options, `env` options.

The guidance sent with a refusal names the command and the reason, and tells the worker to stay in
the worktree, use `.ravdo/ravdo` and local git, and put the need under Follow-ups in its handoff.
Invalid `[worker.approvals]` values fail `worker approve` and are reported once by `worker watch`.

## Prompt shapes

Parsed from the last numbered `Yes`/`No` options block when at most three lines follow it (an older
prompt higher up is never answered). Box-drawing borders are ignored.

| Shape | Recognized by | Keys |
| --- | --- | --- |
| Claude | `Bash command` header, command on the next line, description below | option number; `esc` to refuse |
| Codex | `$ <command>` line and `Reason:` line | the `(y)`, `(p)` hotkeys; `esc` to refuse |
| trust | "Do you trust ..." text | none: never answered |

The policy judges the command line. Claude's description line is also scanned and a deny rule match
on it denies the prompt. A prompt of another kind is escalated with its question. Unrecognized panes
are reported, never answered.

## BLOCKED event

`worker watch` reads the pane when a stretch of BLOCKED begins and appends the verdict:

```
BLOCKED: needs approval: deny git push origin feat/rv-1-demo (rule: git push); run: .ravdo/ravdo worker approve rv1
BLOCKED: needs approval: escalate python3 scripts/regen.py --all; run: .ravdo/ravdo worker approve rv1
```

With `auto = true` an allow or deny verdict is answered by the watch (`-> answered once (key 1)`);
escalations never are. When the pane cannot be read or parsed the line is the plain
`BLOCKED: needs approval`. The notifier receives the same line.

## Launcher verbs

Pane access uses two optional [launcher](worker-launchers.md) verbs, listed in `capabilities` only
when supported. The bundled Herdr launcher supports both (`herdr agent read|send-keys|prompt`). A
launcher without them makes `worker approve` fail naming the missing verb; watch keeps the plain line.

- `read` takes `{worker}` and returns `{text}`, the visible pane.
- `answer` takes `{worker, key, message?}`, presses `key` (a character or `esc`) and then submits
  `message` to the worker, and returns `{sent: true}`.

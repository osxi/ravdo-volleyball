# Worker approval prompts

Reading tier: coordinator and worker reference (on demand).

**This is convenience, not security.** The boundary around a worker is its OS sandbox
([worker sandbox](worker-sandbox.md); ADR-0008 in the ravdo repository): the operating system limits
what a worker can write and reach, whatever a command's text says. One set of rules belongs to that
boundary: a sandboxed Claude worker's file tools (Edit, Write, Read) run outside the sandbox, and deny
rules hold them to the same [paths](worker-sandbox.md#the-boundary). All other permission rules and
`worker approve` read a command's text. They save you prompts and catch ordinary mistakes, and there
are ways around them.

| Worker | Contained by | When a command is not allowed |
| --- | --- | --- |
| Claude, sandboxed (the default) | the OS sandbox | refused; it never prompts |
| Codex, headless | Codex's own sandbox | it fails there; it never prompts |
| Codex in Herdr | Codex's own sandbox | Codex may prompt |
| Claude, headless, `[worker] sandbox = "off"` | **nothing** | refused; it never prompts |
| Claude in Herdr, `[worker] sandbox = "off"` | **nothing** | it prompts |

With `sandbox = "off"` an allowed command runs with your permissions, and a headless Claude worker also
loads the worktree's settings and hooks without asking for folder trust.

`worker approve` is for the workers that prompt. One parked on a prompt shows as BLOCKED, and the
coordinator answers it or passes the exact question to the human:

```
.ravdo/ravdo worker approve <agent> [--once|--always|--deny] [--dry-run] [--worktree PATH]
```

It reads the worker's pane, prints the prompt (command, reason, options) and a verdict, then acts.
Without a flag:

| Verdict | What happens | Exit |
| --- | --- | --- |
| allow | answers yes **once** | 0 |
| deny | refuses, and tells the worker why and what to do instead | 0 |
| escalate | prints `ESCALATE: <agent> asks to run ...` with the reason; sends nothing | 3 |

- `--once` answers yes once to an escalated command. Read the command first.
- `--always` answers "yes, do not ask again". It needs `always = true` (below); no verdict picks it.
- `--deny` refuses, with the same guidance to the worker.
- `--dry-run` prints the verdict, sends nothing and exits 0, also for an escalation.
- `--worktree` is the worker's checkout, for the outside-the-worktree rule. Pass it: without it any
  absolute, `~` or `..` path escalates.

A refused flag or an error exits 1, wrong usage exits 2. Three things no flag overrides:

- **A denied command.** Change `deny` in `ravdo.toml` if the rule is wrong for your project. The
  outside-the-worktree rule cannot be turned off.
- **A prompt with no parsed command** (another kind of prompt, or a screen ravdo does not know). Only
  `--deny` works. To say yes, read the prompt and answer in the worker's pane.
- **A folder-trust prompt.** Every flag is refused: trust belongs to the human, in the pane
  ([worker folder trust](../../worker/README.md)).

"Yes, and switch to auto mode" is never chosen. If a prompt has no other yes, only `--deny` works.

## Policy

```toml
[worker.approvals]
# allow = ["git status", ".ravdo/ravdo", "python3 scripts/*"]  # replaces the default allow list
# deny = ["git push", "gh", "curl"]                            # replaces the default deny list
# always = false  # true lets --always answer "yes, do not ask again" (never chosen automatically)
# auto = false    # true lets `worker watch` answer allow and deny verdicts itself
```

Your list **replaces** the default one, so repeat the defaults you want to keep. An invalid value
fails `worker approve`; `worker watch` reports it.

Only **one simple command** is judged: a program and its words, plain or in quotes. Every other line
escalates, whatever your lists say. A pattern is the first words of a command; `*` and `?` match inside
a word. A deny match beats an allow match, and a command neither list matches escalates. Defaults:

- **allow**: `.ravdo/ravdo` (also `./.ravdo/ravdo`), `git add`, `commit`, `status`, `diff`, `log` and
  `show`, `ls`, `cat`, `head`, `tail`, `grep`, `wc`, `pwd`, `sed -n`.
- **deny**: `git push`, `remote`, `fetch`, `pull`, `clone`, `config`, `clean` and `reset --hard`; `gh`,
  `curl`, `wget`, `ssh`, `scp`, `rsync`, `sudo`, `apt`, `apt-get`, `brew`, `npx`; `pip install`,
  `pip3 install`, `python3 -m pip`, `npm install`, `npm i`, `npm ci`, `yarn add`, `yarn install`,
  `pnpm add`, `pnpm install`, `cargo install`, `go install`, `go get`, `gem install`,
  `bundle install`; `rm -r`, `-R`, `-rf` and `-fr`.

The rules below are built in. They hold whatever your lists say.

**Denied:** a path outside the worktree, as an argument or an option's value (`/dev/null` is fine). A
`grep` pattern and a `git commit -m` message are text, not paths.

**Escalated:** anything but one simple command, and a simple command that can do more than its allow
rule shows. The verdict names the reason. Most have a plainer form that needs no answer:

| The line holds | Examples | Instead |
| --- | --- | --- |
| a chain, a pipe, `&` or parentheses | `git status && git diff`, `ls \| head` | one command at a time |
| a redirect or a heredoc | `ls >out`, `git status 2>/dev/null` | leave it out |
| a substitution or a variable, set or read | `$(date)`, `cat $F`, `RAVDO_JOBS=4 .ravdo/ravdo check`, `env ls` | write the value out; `check --jobs 4` |
| a glob, a brace, `^`, `#` or `!` outside quotes | `git add *.py`, `git diff HEAD^` | name the files; quote literal text: `'HEAD^'` |
| a backslash, an open quote, several lines, or `$`, `!` or a backtick in double quotes | `cat a\ b`, `grep "a$" f` | single quotes: `grep 'a$' f` |
| an outside path attached to an option or inside a word | `git show :/fix`, a URL, `'--cmd=rm /etc/x'` | `--once` |
| an option the policy does not list, for `git`, `grep`, `sed` or `wc` | see below | leave it out |
| a `git commit` that opens the editor | `git commit`, `git commit -a` | `-m`, `-F` or `--no-edit` |
| a `sed` script that does more than print lines | `sed -n 's/a/b/p' f`, `sed -n '/x/p' f` | `sed -n '1,20p' f`, `grep` |
| `ravdo changelog` | `.ravdo/ravdo changelog accept 1.0.0` | review, then `--once` |

`changelog accept` pins an edit of a [released section](checks.md#accepting-a-reviewed-correction),
so the reviewer decides, not the worker. No Codex rule forbids the command, so a Codex worker can run
it without a prompt, and no rule here stops a direct edit of `.ravdo-changelog.json`. Review that
file's diff before merging: `worker finish` [stops until you say so](delegation.md#integration).

These commands may use only the options listed here, in full (`--amen` escalates); any other option
escalates, such as `git commit --amend`, `git add -f` or `git diff --output=x`:

| Command | Options |
| --- | --- |
| `git add` | `-A`, `-u`, `-v`, `-n`, `-N`, `--all`, `--update`, `--verbose`, `--dry-run`, `--intent-to-add` |
| `git commit` | `-m`, `-F`, `-a`, `-q`, `-s`, `-i`, `-o`, `--message`, `--file`, `--no-edit`, `--all`, `--quiet`, `--signoff`, `--allow-empty`, `--verify` |
| `git status` | `-s`, `-b`, `-z`, `-u`, `--short`, `--branch`, `--long`, `--porcelain`, `--ignored`, `--untracked-files` |
| `git diff`, `log`, `show` | the common ones that shape the output or pick commits (`-p`, `-U5`, `-n`, `--stat`, `--cached`, `--oneline`, `--format`, `--since`, ...), but no `%G` format; `_GIT_VIEW` in `approvals.py` has the full list |
| `grep` | those that take no value, `-A`, `-B`, `-C` and `-m` with a number, `--include=`, `--exclude=`, `--exclude-dir=`, `--max-count=`, `--color=`; not `-e` or `-f` |
| `sed` | `-n` and a script of line numbers: `5p`, `'1,20p;30p'`, `'$p'` |
| `wc` | `-l`, `-w`, `-c`, `-m`, `-L` and their long names |

Many harmless lines escalate. Read the line and answer `--once`.

## Shipped permission files

`worker launch` puts a permission file in each worktree. A worker keeps the copy it was launched with:
after an upgrade, relaunch it to get new rules.

- **Claude, sandboxed**: the push, remote, fetch, pull, clone, config, `gh` and `ravdo changelog`
  commands are denied; other commands run in the sandbox.
- **Claude, `sandbox = "off"`**: `claude-settings.json` allows the project command, local git and read
  tools, denies the same git commands and `gh`, and asks only before the plain spellings of a few risky
  commands: `ravdo changelog`, a bare `git commit` (it opens the editor), `git commit --amend`,
  `--no-verify` or `-n`, and `git add --force` or `-f`. It matches text, so a message that holds
  `--amend` or ` -n` can prompt too. Run git as its own call: text from a later command on the line can
  match as well.
- **Codex**: only `forbidden` rules: `git push`, `remote`, `fetch`, `pull`, `clone`, `config`, `add`,
  `commit`, `rebase`, `merge`, and `gh`. They allow nothing, because an allowed command would run
  outside Codex's sandbox. A Codex worker leaves its changes uncommitted, and the coordinator reads
  and commits them.

**Accepted risk: no Codex rule sees inside a script.** Codex judges a line with a redirect, a `$` or a
heredoc as one `bash -lc "<script>"`, so `git push 2>&1`, or a command hidden in a redirect target,
matches no rule and runs without a prompt. Codex's `workspace-write` sandbox is what holds it: it
refuses the network and writes to the git directory. It allows writes in the worktree and in `/tmp`,
and it does not limit what a script reads.

## Prompt shapes

ravdo reads the last numbered yes/no options in the pane, with at most three lines below them, so an
older prompt higher up is never answered.

| Shape | Recognized by | Keys |
| --- | --- | --- |
| Claude | a `Bash command` header and "Do you want to proceed?" | the option's number; `esc` to refuse when the prompt shows it |
| Codex | a `$ <command>` line right above the options | the `(y)` and `(p)` hotkeys; `esc` to refuse |
| trust | "Do you trust ..." | never answered |

A command shown on several lines is never allowed, and one denied line denies it; for Codex it is not
parsed at all. Claude's description and Codex's `Reason:` line are judged too: a description that is
itself a denied command denies the prompt, and one that only mentions such a command or an outside path
escalates it.

## BLOCKED event

When a worker blocks, `worker watch` adds the verdict and the command to run. The
[notifier](worker-notifiers.md) gets the same line:

```
BLOCKED: needs approval: deny git push origin feat/rv-1-demo (rule: git push); run: .ravdo/ravdo worker approve rv1
BLOCKED: needs approval: escalate python3 scripts/regen.py --all; run: .ravdo/ravdo worker approve rv1
```

With `auto = true` the watch answers allow and deny verdicts itself (`-> answered once (key 1)`),
never an escalation. When the pane cannot be read, the line has no verdict.

## Launcher verbs

`worker approve` needs two optional [launcher](worker-launchers.md#optional-verbs) verbs: `read`
returns the visible pane, and `answer` presses a key and then sends the worker a message. The Herdr
launcher has both. After the key it waits up to 5 seconds for the prompt to close; if it does not, the
command fails and the message was not sent. The headless launcher has no `answer`, because its workers never prompt.
Without a verb `worker approve` fails and names it.

## Known limitations

- Only what a worker prompts for is judged. Git configuration, attributes and hooks can still run
  programs on an allowed line, and so can variables already set in the worker's shell.
- An allowed `.ravdo/ravdo` command runs the worktree's own code: tests, hooks and check jobs.
- A denied command escalates instead of being denied when the line is not one simple command:
  `git status && git push`, `git push 2>&1`, `X=1 git push`. `--once` then answers yes to all of it, so
  read the whole line first.
- Options are checked only for the commands in the table above, by the name typed. Another command your
  `allow` list names, such as `git rebase` or `/usr/bin/git`, is judged by its first words and its
  paths only.
- The shipped Claude settings ask for far less than `worker approve` escalates. These may run without a
  prompt: a shortened name (`--amen`, `--no-veri`), a letter later in a cluster (`-an`, `-Af`), a name
  the shell builds (`--a""mend`), other editor forms (`git commit -a`, `-e`), the patch, interactive,
  signing, template, trailer, verbose and `--fixup=amend:` options, `git status -v`, and the `diff`,
  `log` and `show` options above, such as `--output` and `--ext-diff`.
- The `grep` rules were compared with GNU grep and with the ugrep that Claude Code's shell uses, not
  with other versions or under zsh.

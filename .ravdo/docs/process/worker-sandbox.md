# Worker sandbox

Reading tier: worker reference (on demand).

`ravdo worker launch` runs a Claude worker's shell commands in Claude Code's OS sandbox
(bubblewrap, Linux). The operating system then limits what the worker writes, reads and reaches,
whatever a command's text says. Codex workers use Codex's own sandbox and are not changed by this.
It is the same in a Herdr pane and with the [headless
launcher](worker-launchers.md#the-headless-launcher), also when a correction continues the session.

## Requirements and opting out

Linux with `bwrap` and `socat` (Debian and Ubuntu: `sudo apt install bubblewrap socat`), and a
system that allows user namespaces. `.ravdo/ravdo doctor` runs a real bubblewrap probe. When the
sandbox cannot run, launch refuses before it creates anything and says why; it never falls back.

```toml
[worker]
sandbox = "off"                          # default "on"; the worker then runs with your permissions
sandbox_write = ["~/.cache/go-build"]    # more folders the worker may write; made if missing
```

macOS needs `sandbox = "off"`: nothing here was tested there. With `"off"` a launch works as it did
before the sandbox, with the shipped permission rules, and says so. `sandbox_write` is for tool
caches (Go, Cargo and the like). A path that would open the main checkout, a credential folder or
`~/.claude` is refused. Prefer a cache inside the worktree when the tool allows it. The worker gets
`UV_OFFLINE=1`, so uv uses what `setup` cached; other tools may need their own offline setting.

## What launch does

1. Runs the preflight, then creates the worktree and branch as always.
2. Runs `[commands].setup` in the new worktree, online and outside the sandbox: it is the base
   branch's code. A failed setup is reported and the launch goes on.
3. Detaches HEAD. Git refs are read-only for the worker, so it commits on the detached HEAD.
4. Puts a one-line file `commondir` in the shared `.git`. Git reads its config, and so commands to
   run, from the folder that file names; it names `.git` itself, and the worker cannot change it. If
   something else is there, every `ravdo worker` command stops. Closing the last worker removes it.
5. Writes `worker.json` (branch, worktree, the commit the branch is on) and `settings.json` to
   `reports/workers/<branch>/` in the main checkout, which the worker cannot write. Do not delete
   that folder or `commondir` while a worker lives.
6. Starts the agent with `--settings <that file>`, `--permission-mode dontAsk`,
   `--setting-sources user` and `--strict-mcp-config`. Settings, hooks and MCP servers in the
   worktree are not loaded, because they would run outside the sandbox. Claude Code then does not
   load the project's `CLAUDE.md` either, so the contract tells the worker to read it.

The task's text is in the worktree at `reports/<id>-task.md`, since the board may need the network.

## The boundary

| | Allowed | Refused |
| --- | --- | --- |
| Write | the worktree, its own temp folder, the CPU share folder, `sandbox_write`, git objects and the worktree's own git folder | everything else; `.claude/`, `.mcp.json` and `.git` in the worktree; git refs, tags, logs, config, hooks, info and the main index |
| Read | the rest of the disk | credentials that existed at launch (`~/.ssh`, `~/.config/gh`, `~/.codex`, `~/.npmrc`, `~/.claude.json` and others) |
| Network | nothing | every host, Unix sockets (so `herdr` too), WebFetch and WebSearch |
| Environment | the provider's own sign-in variable | variables that look like tokens, hidden from the shell only |

File tools (Edit, Write, Read) run outside the sandbox; permission rules hold them to the same
paths. Under `dontAsk` nothing prompts: what is not allowed is refused. A command with a shell
variable, such as a trailing `; echo "exit=$?"`, was refused too; the same command without it ran.

## The branch

`worker finish`, `close` and `refresh` move `feat/<prefix>-N-slug` to the worktree's HEAD, only as a
fast-forward from where ravdo last put it. `refresh` is the one command that rewrites it, after its
own rebase. They stop when somebody else moved the branch, when the worker rewrote commits already on
it, or when HEAD points at a branch. Before merging by hand, run `worker refresh <ID>` or
`worker close <ID>`: until then the branch does not have the worker's commits.

## What was tested

Linux only (Debian 13, Claude Code 2.1.357, bubblewrap 0.12.0, socat 1.8.0.3), with `claude -p` in
throwaway repositories and the settings file launch generates. Refused as meant: writes to
`.git` and `.claude/` in the worktree, `.mcp.json`, the main checkout, home, another worktree's git
folder, git refs, tags, `packed-refs`, config, hooks, the main index and object alternates; writing,
replacing, renaming, linking or deleting `commondir`; reads of the credential files and folders this
machine has; the network, even for a host the settings allowed; Unix sockets; and the file tools
through a symlink to a file outside or to a credential. Worked: add, commit, amend, rebase and this
repository's `check`. An interactive worker in a Herdr pane was launched, refused the same writes,
reads and network, committed, and had its branch moved by `refresh`; `resume` and `finish` were not
tried on one.

`commondir` holds `./.` because of what else reads it: libgit2 1.9.8 finds no repository with `.`, and
Claude Code moves `../.git` or an absolute path away, after which git fails in the main checkout while
a worker command runs. With `./.`, git 2.47.3, libgit2, GitPython, dulwich and Herdr worked; JGit,
go-git and gitoxide were not tried.

## Known limitations

- **You are outside the boundary.** `check`, `worker finish`, a git hook or any command you run on a
  worker's branch runs its code with your permissions. Read the diff first.
- A plain `git status` or `git diff` in a worker's worktree, also one that your prompt or editor runs,
  looks inside submodules, and a nested repository the worker made can run commands from its config.
  `ravdo worker` commands do not look inside. Until you have read the diff, add
  `--ignore-submodules=dirty`, or run `git diff <base>...<branch>` in the main checkout.
- A single file is held only until something outside replaces it. When you commit, switch branches or
  run `git gc` in the main checkout, a worker command that is already running can then write `index`,
  `HEAD` or `packed-refs`, and so move a packed ref. The next command is held again. In
  the same way a replaced credential file becomes readable, and any Claude Code session of yours
  replaces `~/.claude.json` often.
- The worker can create new files at the top of the shared `.git`, such as a stray `index.lock`, and
  add, damage or delete objects in `.git/objects`.
- While a worker command runs, git cannot change the repository's config ("could not lock config
  file"). Run it again.
- The worker reads the rest of your home folder, other projects included. A credential file made
  after launch, or in a place not listed, is readable.
- Signed commits fail in the sandbox: the keys and the agent socket are hidden. If your git config
  signs every commit, turn `commit.gpgSign` off for the repository and sign the merge.
- Your own `~/.claude/settings.json` still loads, with its hooks and allow rules. A command in its
  `sandbox.excludedCommands` that its rules also allow runs outside the sandbox; launch names them.
- Inside the sandbox `git status` lists placeholders (`.bashrc`, `.mcp.json`, ...) and `git add -A`
  fails. Claude Code can leave empty entries such as `config.worktree` and `lfs` in the shared `.git`.
- A task that must change `.claude/` or `.mcp.json` cannot be done by a sandboxed worker.
- A path with a character such as `[`, `*` or `(` is refused, because the rules read it as a pattern.
- The temp folder is in the system's temp directory. If a reboot empties that, remove the worktree and launch again.

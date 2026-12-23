"""`ravdo worker approve`: read a worker's approval prompt, apply the policy, answer or escalate.

The pane is read and the answer typed through the launcher's optional `read` and `answer` verbs
(docs/process/worker-approvals.md). Parsing and policy are pure functions of text and config, so
they are tested against fixture panes. Nothing is answered "always" unless the config says so, a
folder-trust prompt is never answered, and a command the deny rules match is never allowed.
"""

import fnmatch
import os
import re
import shlex
import sys
from dataclasses import dataclass, field

from . import adapter, config, launcher

ESCALATED = 3  # exit status: nothing was sent; a human decides
USAGE = (
    "usage: ravdo worker approve <agent> [--once|--always|--deny] [--dry-run] [--worktree PATH]\n"
    "  no flag   apply the policy: allow answers yes once, deny refuses and tells the worker\n"
    "            what to do differently, anything else is printed and exits 3 (escalate)\n"
    "  --once    answer yes once an escalated command (never one the deny rules match)\n"
    "            --once and --always are refused when no command was parsed\n"
    "  --always  answer yes and do not ask again; needs [worker.approvals] always = true\n"
    "  --deny    refuse the command and tell the worker what to do differently\n"
    "  --dry-run print the parsed prompt and verdict; send nothing\n"
    "  --worktree  the worker's checkout, for the outside-the-worktree rule"
)

ALLOW = [
    ".ravdo/ravdo",
    "./.ravdo/ravdo",
    "git add",
    "git commit",
    "git status",
    "git diff",
    "git log",
    "git show",
    "ls",
    "cat",
    "head",
    "tail",
    "grep",
    "wc",
    "pwd",
    "sed -n",
]
DENY = [
    "git push",
    "git remote",
    "git fetch",
    "git pull",
    "git clone",
    "git config",
    "git clean",
    "git reset --hard",
    "gh",
    "curl",
    "wget",
    "ssh",
    "scp",
    "rsync",
    "sudo",
    "apt",
    "apt-get",
    "brew",
    "pip install",
    "pip3 install",
    "python3 -m pip",
    "npm install",
    "npm i",
    "npm ci",
    "npx",
    "yarn add",
    "yarn install",
    "pnpm add",
    "pnpm install",
    "cargo install",
    "go install",
    "go get",
    "gem install",
    "bundle install",
    "rm -rf",
    "rm -fr",
    "rm -r",
    "rm -R",
]
UNSAFE_ENV = re.compile(
    r"^(LD_\w*|DYLD_\w*|GIT_\w*|PATH|HOME|IFS|SHELL|ENV|BASH_ENV|PYTHONPATH|PYTHONSTARTUP"
    r"|NODE_OPTIONS|RUBYOPT|PERL5OPT|PAGER|EDITOR|SSH_\w*)$"
)
# The only variables an allowed line may set, each with the values trusted for it. Any other can
# choose a program, a configuration file or options for an allowed command or for one it starts
# (`VISUAL`, `XDG_CONFIG_HOME`, `RAVDO_ROOT`, ...), and no list of such names is complete.
SAFE_ENV = {
    "RAVDO_JOBS": re.compile(r"[0-9]*"),  # a project's command may expand it unquoted
    "UV_CACHE_DIR": re.compile(r".*", re.S),  # a path, judged like any other
}
ASSIGN = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", re.S)
OPTION = re.compile(r"^[❯›>▶*]?\s*(\d+)[.)]\s+(\S.*)$")
HOTKEY = re.compile(r"\((esc|[a-z])\)\s*$", re.I)
ALWAYS = re.compile(r"don.?t ask again|always|for this session|allow all", re.I)
AUTO = re.compile(r"\bswitch to\b|\bauto mode\b", re.I)  # changes the mode: never chosen
REASON = re.compile(r"^Reason:\s*(.*)$")
RULE = re.compile(r"^╌{3,}$")  # frames Claude's command
BASH_QUESTION = "Do you want to proceed?"
CODEX_QUESTION = "Would you like to "  # opens a live prompt, above its `Reason:` line
# Unindented agent output or a new prompt frame: whatever is above it is not the live prompt.
BREAK = re.compile(r"^([●⏺]|[╭╰]?─{10,}[╮╯]?\s*$)")
TRUST = re.compile(r"do you trust|trust the (files|contents)|work in this folder", re.I)
BOX = " │┃╭╮╰╯─┌┐└┘├┤\t"
FOOTER_LINES = 3  # lines after the options that still count as a live prompt
REDIRECTS = {">", ">>", "<", ">&", "<&", "<<", "<<<", "&>", "&>>"}
OPERATORS = set("();&|<>")
# Unquoted digits that start a word and touch `<` or `>`: bash may read them as a descriptor.
DESCRIPTOR = re.compile(r"(?<![^ \t;&|()<>])[0-9]+(?=[<>])")
CLOSE = re.compile(r"[<>]&[ \t]*-")  # bash ends the redirect at this `-`: `>&-x` passes `x`
# A word bash may take as the name of the redirect it touches (`{v}>out`, `{a[0]}<in`) and so not
# pass to the command. Looser than bash: any unquoted braces match, whatever is between them.
NAMED = re.compile(r"(?<![^ \t;&|()<>])\{[^ \t;&|()<>]*\}(?=[<>])")
# A `#` that bash reads as the start of a comment: unquoted and first in its word.
COMMENT = re.compile(r"(?<![^ \t;&|()<>])#")
# The redirects dash, zsh or busybox sh read differently from bash, which the policy follows.
OTHER_SHELL = re.compile(
    r"&>>?"  # dash: `&` ends the command, and what follows starts the next one
    r"|(?<![^ \t;&|()<>])[0-9]{2,}(?=[<>])"  # a word in dash and zsh; busybox sh drops a huge one
    r"|>[>&]*!"  # zsh: `!` is part of the operator, so the next word is the target
    r"|[<>]&[ \t]*-(?=[^ \t;&|()<>])"  # zsh and busybox sh: a file such as `-x`
    r"|<[0-9]*-[0-9]*>"  # zsh: a glob of numbered file names, not two redirects
    r"|[<>]&?[ \t]*="  # zsh: a target `=name` is the path of the command `name`
    # zsh: `{v} >out` names the redirect despite the blank, so the command does not get `{v}`
    r"|(?<![^ \t;&|()<>])\{\w+\}(?=[ \t]+[<>])"
)
WORD = re.compile(r"[^ \t;&|()<>]+")  # in a line whose quoted text is masked
EMPTY_QUOTES = re.compile(r"""(?:""|'')*$""")  # they leave what follows at the start of its word
# So may zsh's `$^`, `$=` and `$~`, quoted or not, which leave nothing when they name nothing.
ZSH_FLAG = re.compile(r"\$[\^=~]")
# The grep options that name no file; e takes a pattern and A, B, C, m take a number.
GREP_SHORT = re.compile(r"^-[EFGHILPRZabchilnoqrsvwxz]*(?:([ABCem])(.*))?$", re.S)
GREP_FLAGS = set(
    "--basic-regexp --extended-regexp --fixed-strings --perl-regexp --ignore-case --invert-match "
    "--word-regexp --line-regexp --count --files-with-matches --files-without-match --text "
    "--only-matching --quiet --silent --no-messages --recursive --dereference-recursive "
    "--line-number --with-filename --no-filename --color".split()
)
GREP_VALUED = {"--color", "--include", "--exclude", "--exclude-dir", "--max-count"}
# The `sed` options that name no file and write none; `e` takes a script.
SED_SHORT = re.compile(r"-[Ensruz]*(?:(e)(.*))?", re.S)
SED_FLAGS = set(
    "--quiet --silent --regexp-extended --separate --null-data --unbuffered --posix --debug".split()
)
# The `sed` scripts the policy trusts: `;`-separated commands that only print, delete or move on,
# each after at most two addresses. Here a regex ends at its first unescaped `/`. GNU sed also
# keeps a `/` inside `[...]` in the regex, so its regex can be longer. `]` fits only inside a regex
# here, so the longer one ends where one of these does: sed finds no command that is unread here.
_REGEX = r"/(?:[^\\/]|\\.)*/(?:[ \t]*[IM])*"
_FIRST = rf"(?:[0-9]+(?:~[0-9]+)?|\$|{_REGEX})"
_SECOND = rf"(?:[0-9]+|[+~][0-9]+|\$|{_REGEX})"
_ADDRESS = rf"{_FIRST}(?:[ \t]*,[ \t]*{_SECOND})?[ \t]*"
# Each run of blanks has one place to match, so a script that fails does not backtrack for long.
_PART = rf"[ \t]*(?:(?:{_ADDRESS})?(?:![ \t]*)?[dlnNpPqQ=][ \t]*)?"
SED_SCRIPT = re.compile(rf"{_PART}(?:;{_PART})*")
EXPANDS = re.compile(r"[*?\[{]")  # the shell may turn such a word into several file names
# A path component whose glob can match `..`: in sh, and in bash without `globskipdots`, only a
# literal leading dot (quoted or not) lets it.
DOTDOT = re.compile(r"(?:^|/)\.\.?[*?\[]")
# The start of a component that cannot: after the dot it needs two more characters (`??`), a
# second dot and one more (`.?`), or a non-dot (`[!.]`). Trusted only in a wholly unquoted word:
# a quoted `!` does not negate.
NOT_DOTDOT = re.compile(r"(?<![^/])\.(?:\?\?|\.\?|\[!\.\])")
# The start of a word whose unquoted glob can match an option: the glob comes first, or after a
# literal `-`. A long option with a literal `=` (`--include=*.py`) can only match its own values.
INTO_OPTION = re.compile(r"(?!--[^*?\[=]*=)(?:-[^*?\[]*)?[*?\[]")
# The same start, literal `=` or not, before a `/`: its values can hold a path. A folder named
# `--file=..` makes `*/x` and `--file=*/x` the option `--file=../x`.
INTO_PATH = re.compile(r"(?:-[^*?\[/]*)?[*?\[][^/]*/")
# A glob only zsh reads, with `extendedglob`: `^` (negation) and `#` (repetition). A `#` that
# starts a word repeats nothing.
ZSH_GLOB = re.compile(r"\^|(?<!^)#")
# Every unquoted character that can make zsh read a word as a glob; `<` and `(` split the line.
ZSH_WILD = re.compile(r"[*?\[^]|(?<!^)#")
# The starts only zsh can expand into an option: `^` first, or a first character that `#` lets
# occur no times (`a#-x` matches `-x`; `a##` keeps the `a`). So can a literal `-` before a glob.
_ZSH_FIRST = r"\^|[^#/]#[^#/]"
# A long option stays itself only when literal text and a `=` that no `#` follows come first:
# `--x=#*` and `--x~y=*` both match a file named `--x`.
ZSH_INTO_OPTION = re.compile(rf"(?!--[^*?\[^#~=]*=(?!#))(?:{_ZSH_FIRST}|-[^*?\[^#]*[*?\[^#])")
ZSH_INTO_PATH = re.compile(rf"(?:{_ZSH_FIRST}|-[^*?\[^#/]*[*?\[^#])[^/]*/")  # as `INTO_PATH`
# A short option, up to where a value attached to it can start at the latest: after the option
# character, further letters and digits can be options too (`-rf/x` is `-r -f /x`).
SHORT_CLUSTER = re.compile(r"-[^-][^\W_]*")
# Punctuation a value can follow further into such a word (`-Wl,/x`): all but `.`, `/` and `~`,
# which belong to the path itself (`-Wl,./x` is inside the worktree).
SEPARATOR = re.compile(r"[^\w./~]|_")
# A further short option after such punctuation, up to where its own attached value can start at
# the latest (`-Wl,-L/x`).
NESTED_CLUSTER = re.compile(r"(?:[^\w./~-]|_)-[^\W_]*")
# The same two in a long option or a word with no dash. A space is not punctuation there, and a
# `/` right after `)`, `]`, `}`, `*`, `?` or `_` ends a folder name (`app/[id]/x`, `__x__/y`).
WORD_SEPARATOR = re.compile(r"(?![)\]}*?_]/)(?:[^\w./~\s]|_)")
WORD_CLUSTER = re.compile(r"(?:[^\w./~\s)\]}*?-]|_)-[^\W_]*")
# git's `@~1` and `^~2` count commits: here the `~` names no home, but `..` can still follow.
ANCESTOR = re.compile(r"~\d+(?![\d/])")
# The commands none of whose options opens, writes or runs a file.
PLAIN = {"cat", "head", "ls", "pwd", "tail"}
# The typed options that let an allowed git command write a file, rewrite history, run a program or
# skip hooks: `name: (values, effect)`. git can take an unambiguous start of a name, so any start
# counts. With `values`, only such a value does it.
_GIT_ADD_PICKS = (None, "run an editor or another program from an interactive session")
# `status` and `commit` show a diff, through a configured textconv driver, only when asked to.
_GIT_VERBOSE = (None, "run a configured text conversion program")
# One table for `diff`, `log` and `show`, looser than git: `diff` checks no signature.
_GIT_VIEW = {
    "output": (None, "write a file"),
    "ext-diff": (None, "run a configured diff program"),
    "textconv": (None, "run a configured text conversion program"),
    "submodule": (re.compile("diff"), "run a diff program a submodule configures"),
    "show-signature": (None, "run gpg"),
    "remerge-diff": (None, "run a configured merge driver"),
    "diff-merges": (re.compile("r|remerge"), "run a configured merge driver"),
    "alternate-refs": (None, "run a configured command"),
}
GIT_LONG = {
    "add": {
        "force": (None, "add ignored files"),
        "edit": (None, "run the editor"),
        "interactive": _GIT_ADD_PICKS,
        "patch": _GIT_ADD_PICKS,
    },
    "commit": {
        "amend": (None, "rewrite the last commit"),
        "no-verify": (None, "skip its pre-commit and commit-msg hooks"),
        "edit": (None, "run the editor"),
        "reedit-message": (None, "run the editor"),
        "template": (None, "run the editor"),
        "fixup": (re.compile("(?:amend|reword):.*"), "run the editor"),
        "interactive": _GIT_ADD_PICKS,
        "patch": _GIT_ADD_PICKS,
        "gpg-sign": (None, "run gpg"),
        "trailer": (None, "run a configured trailer command"),
        "verbose": _GIT_VERBOSE,
    },
    "status": {"verbose": _GIT_VERBOSE},
    "diff": _GIT_VIEW,
    "log": _GIT_VIEW,
    "show": _GIT_VIEW,
}
# Full options that also start a name above; git reads them as themselves.
GIT_EXACT = {"--text"}
# The short options of the commands that have such ones: (the letters that stand for a long name
# above, the other letters without a value, the letters whose value is the rest of the word).
GIT_SHORT = {
    "add": ({"f": "force", "e": "edit", "i": "interactive", "p": "patch"}, "nvuANh", ""),
    "commit": (
        {
            "e": "edit",
            "c": "reedit-message",
            "t": "template",
            "p": "patch",
            "S": "gpg-sign",
            "v": "verbose",
            "n": "no-verify",
        },
        "qsaiozh",
        "mFCu",
    ),
    "status": ({"v": "verbose"}, "sbzh", "uM"),
}
# A `git commit` word whose `-m` takes the rest of it as the message: only letters without a value
# come before the `m`.
COMMIT_MESSAGE = re.compile(rf"-[{GIT_SHORT['commit'][1]}]*m")
# `git commit` starts the editor unless these long options, or the short letters `mFC`, give it a
# message; `--no-edit`, the dry-run forms and the help start none either.
COMMIT_SOURCES = {"--message", "--file", "--reuse-message", "--fixup"}
COMMIT_NO_EDITOR = {"--no-edit", "--dry-run", "--short", "--porcelain", "--long", "--null"}
COMMIT_NO_EDITOR |= {"--help"}
# What a `--no-` form, or a start of one, can take back (`-z --no-null` is no dry run).
COMMIT_CANCELS = ("message", "file", "reuse-message", "fixup", "dry-run", "short", "porcelain")
COMMIT_CANCELS += ("long", "null")
# The other options whose value can be the next word, which is then no option.
COMMIT_VALUED = ("author", "date", "cleanup", "pathspec-from-file", "squash")
# A `log` or `show` format that makes git run gpg to check a signature (`%G?`, `%GS`).
GIT_SIGNATURE = re.compile(r"%[-+ ]?G")
DOLLAR = re.compile(r"[\w@*#?!$\-\[({]")  # after a live `$`, these make bash expand it
# After a live `$`, these make zsh expand or drop what bash keeps as text: the flags `=`, `^`, `~`
# and `+`, and a character outside ASCII, which zsh may read as part of a parameter's name. Which
# ones it does depends on its locale, so all count.
ZSH_DOLLAR = re.compile(r"[=^~+]|[^\x00-\x7f]")
# What a backtick pair holds: up to the next backtick that no backslash escapes, quoted or not.
BACKTICKED = re.compile(r"(?:[^\\`]|\\.)*", re.S)
ANSI_C = re.compile(r"\$'(?:[^\\']|\\.)*'?", re.S)  # `\'` does not end it
PARAMETER = re.compile(r"\$\{[^{}]*\}")
OPENER = re.compile(r"\$\(|`")  # what starts a substitution
HEREDOC = re.compile(r"(?<!<)<<(?!<)")  # also `<<` as a shift or in quotes; not `<<<`
NEST_LIMIT = 20  # substitutions nested deeper are not read
# A brace list or sequence (closed loosely, as `{a},b}` is one), or a `~` after `=` or `:`.
HIDDEN = re.compile(r"\{[^ \t;&|<>()]*?(?:,|\.\.)[^ \t;&|<>()]*?\}|[=:]~")
GUIDANCE = (
    "The coordinator declined {what}: {reason}. Do not run it or an equivalent. Stay inside "
    "the worktree and use only {cli} and local git add, commit, status and diff; never push, add "
    "remotes or use the network. If the step is needed, say so under Follow-ups in your handoff "
    "and continue with the rest of the task."
)


class ApprovalError(Exception):
    pass


class Word(str):
    """A shell token. `globs`: bash may expand it into several file names. `operator`: it is
    unquoted shell syntax. `descriptor`: it is the number of the redirect that follows.
    `dotdot`: it holds an unquoted glob that can match `..`. `option`: it holds an unquoted glob
    that bash or zsh can match to a word starting with `-`. `option_path`: such a word can also
    hold a path. `zsh_glob`: it holds a glob only zsh reads (`^`, `#`). `cuts`: for a word zsh
    reads as a glob, the text before each unquoted `~`, which zsh may pass instead of the word.
    `assigns`: it starts with a name and a `=` that are unquoted, as a shell assignment must.
    `quoted`: the line quotes or escapes some of it."""

    def __new__(
        cls,
        text: str,
        globs: bool,
        operator: bool,
        descriptor: bool,
        dotdot: bool,
        option: bool,
        option_path: bool,
        zsh_glob: bool,
        cuts: tuple[str, ...],
        assigns: bool,
        quoted: bool,
    ):
        word = super().__new__(cls, text)
        word.globs, word.operator, word.descriptor = globs, operator, descriptor
        word.dotdot, word.option, word.option_path = dotdot, option, option_path
        word.zsh_glob, word.cuts, word.assigns = zsh_glob, cuts, assigns
        word.quoted = quoted
        return word


@dataclass
class Option:
    number: int
    label: str
    key: str


@dataclass
class Prompt:
    shape: str  # claude | codex | trust | other
    command: str = ""
    reason: str = ""
    question: str = ""
    options: list[Option] = field(default_factory=list)

    def choice(self, kind: str) -> Option | None:
        """The option for `once`, `always` or `deny`; None when the prompt has none."""
        for option in self.options:
            yes = option.label.lower().startswith("yes") and not AUTO.search(option.label)
            no = option.label.lower().startswith("no")
            if (
                (kind == "deny" and no)
                or (kind == "once" and yes and not ALWAYS.search(option.label))
                or (kind == "always" and yes and ALWAYS.search(option.label))
            ):
                return option
        return None


def claude_body(below: list[str]) -> tuple[str, str]:
    """(command, description) from the lines under a `Bash command` header."""
    rules = [i for i, line in enumerate(below) if RULE.match(line)]
    if not rules:
        body = [x for x in below if x and not x.lower().startswith("do you want")]
        return (body[0] if body else ""), " ".join(body[1:])
    # Outermost rules: several lines stay newline-joined, which the policy never allows.
    command = "\n".join(x for x in below[rules[0] + 1 : rules[-1]] if x)
    described = [x for x in below[: rules[0]] if x and not x.startswith("Tip:")]
    return command, " ".join(described)


def passed(between: list[str]) -> bool:
    """Whether these raw lines show that the screen moved past what is above them."""
    for line in between:
        option = OPTION.match(line.strip(BOX).rstrip())
        if BREAK.match(line) or (option and option.group(2).lower().startswith(("yes", "no"))):
            return True
    return False


def codex_reason(above: list[str]) -> str:
    """The live prompt's `Reason:` line from the raw lines above its `$` line, else ''."""
    for line in reversed(above):
        shown = line.strip(BOX).strip()
        found = REASON.match(shown)
        if found:
            return found.group(1).strip()
        if passed([line]) or re.match(rf"\$\s|{CODEX_QUESTION}", shown):
            break
    return ""


def parse(text: str) -> Prompt | None:
    """The live approval prompt at the end of a pane, or None when the pane shows none."""
    lines = [line.strip(BOX).rstrip() for line in text.splitlines()]
    found = [(i, OPTION.match(line.strip())) for i, line in enumerate(lines)]
    found = [(i, m) for i, m in found if m]
    start = next((n for n in range(len(found) - 1, -1, -1) if found[n][1].group(1) == "1"), None)
    if start is None:
        return None
    block = []
    for index, match in found[start:]:
        if int(match.group(1)) != len(block) + 1:
            break
        block.append((index, match))
    last = block[-1][0]
    if sum(1 for line in lines[last + 1 :] if line.strip()) > FOOTER_LINES:
        return None
    options = []
    for _, match in block:
        label = match.group(2).strip()
        hotkey = HOTKEY.search(label)
        key = hotkey.group(1).lower() if hotkey else match.group(1)
        options.append(Option(int(match.group(1)), label, key))
    prompt = Prompt("other", options=options)
    switches = any(AUTO.search(o.label) for o in options)  # still a live prompt to show or deny
    if not (prompt.choice("once") or switches) or not prompt.choice("deny"):
        return None
    above = [line.strip() for line in lines[: block[0][0]]]
    prompt.question = next((line for line in reversed(above) if line), "")
    near = "\n".join(above[-12:])
    if TRUST.search(near):
        prompt.shape = "trust"
        return prompt
    for n in range(len(above) - 1, -1, -1):
        shell = re.match(r"^\$\s+(.+)$", above[n])
        if shell and not any(above[n + 1 :]):  # live only when just the options follow it
            prompt.shape, prompt.command = "codex", shell.group(1).strip()
            prompt.reason = codex_reason(text.splitlines()[:n])
            return prompt
        if re.match(r"^Bash command\b", above[n]):
            between = text.splitlines()[n + 1 : block[0][0]]
            if prompt.question == BASH_QUESTION and not passed(between):
                prompt.shape = "claude"
                prompt.command, prompt.reason = claude_body(above[n + 1 :])
            return prompt
    return prompt


def settings(cfg: config.Config) -> dict:
    table = cfg.get("worker", "approvals", default={})
    if not isinstance(table, dict):
        raise ApprovalError("[worker.approvals] must be a table")
    out = {"allow": ALLOW, "deny": DENY, "always": False, "auto": False}
    for key, value in table.items():
        if key not in out:
            raise ApprovalError(f"worker.approvals.{key}: unknown key ({', '.join(out)})")
        listed = isinstance(out[key], list)
        if listed and not (isinstance(value, list) and all(isinstance(v, str) for v in value)):
            raise ApprovalError(f"worker.approvals.{key} must be a list of command patterns")
        if not listed and type(value) is not bool:
            raise ApprovalError(f"worker.approvals.{key} must be true or false")
        out[key] = value
    return out


def matches(pattern: str, tokens: list[str]) -> bool:
    """Token-prefix match; `*` and `?` match inside a token."""
    want = pattern.split()
    return (
        bool(want)
        and len(tokens) >= len(want)
        and all(fnmatch.fnmatchcase(t, w) for t, w in zip(tokens, want, strict=False))
    )


def outside(value: str, worktree: str) -> str:
    """'' when `value` is not a path or is inside the worktree, else why it is not."""
    path = value.split("=", 1)[1] if value.startswith("-") and "=" in value else value
    if not path.startswith(("/", "~")) and ".." not in path.split("/"):
        return ""
    if path == "/dev/null":
        return ""
    if not worktree:
        return f"{path} is a path and the worktree is unknown"
    if path.startswith("~"):
        return f"{path} is outside the worktree"
    resolved = os.path.normpath(os.path.join(worktree, path))
    root = os.path.normpath(worktree)
    return (
        ""
        if resolved == root or resolved.startswith(root + os.sep)
        else (f"{path} is outside the worktree")
    )


def grep_patterns(words: list[Word]) -> set[int]:
    """Indexes of the words `grep` reads as patterns, not files; none when that is unsure."""
    patterns, positional, options, n = [], [], True, 1
    while n < len(words):
        word = words[n]
        short = GREP_SHORT.match(word)
        name, equals, _ = word.partition("=")
        if not options or word == "-" or not word.startswith("-"):
            positional.append(n)
        elif word == "--":
            options = False
        elif name == "--regexp" or (short and short[1] == "e"):
            if positional:  # that earlier word is then a file
                return set()
            if not (equals if name == "--regexp" else short[2]):
                n += 1
            patterns.append(n)
        elif short and short[1]:
            value = short[2]
            if not value:
                n += 1
                value = words[n] if n < len(words) else ""
            if not value.isdigit():
                return set()
        elif not (short or word in GREP_FLAGS or (equals and name in GREP_VALUED)):
            return set()  # -f, --file and unknown options: every word stays a possible file
        n += 1
    patterns = patterns or positional[:1]
    return {n for n in patterns if n < len(words) and not words[n].globs}


def sed_risk(words: list[Word]) -> str:
    """'' when this `sed` command runs only trusted scripts and options, else why that is unsure."""
    given, rest, n = [], [], 1
    while n < len(words):
        word = words[n]
        short = SED_SHORT.fullmatch(word)
        name, equals, value = word.partition("=")
        if word == "--":
            rest += words[n + 1 :]
            break
        if word == "-" or not word.startswith("-"):
            rest.append(word)
        elif rest:  # POSIXLY_CORRECT or a comment can stop `sed` from reading it as an option
            return f"the `sed` option `{word}` follows another word, so the script is unsure"
        elif name == "--expression" or (short and short[1]):
            attached = bool(equals) if name == "--expression" else bool(short[2])
            if name != "--expression":
                value = short[2]
            if not attached:
                n += 1
                if n == len(words):
                    break
                word = value = words[n]
            given.append((value, word))
        elif not (short or word in SED_FLAGS):
            return f"the `sed` option `{word}` is not one the policy trusts"
        n += 1
    scripts = given or [(word, word) for word in rest[:1]]
    if not scripts:
        return "`sed` has no script the policy can read"
    for script, word in scripts:
        if word.globs or word.zsh_glob or not SED_SCRIPT.fullmatch(script):
            return (
                f"the `sed` script `{script}` is not known to only print: it may run a command "
                "or read or write a file"
            )
    return ""


def glob_risk(words: list[Word]) -> str:
    """'' when no file name a glob expands to can be an option that matters, else why one can."""
    command = words[0]
    if command in PLAIN:
        return ""
    for word in words[1:]:
        # `grep` writes and runs nothing, and a file such an option names without a `/` is in the
        # worktree. `judge()` checks the pattern that the option can turn into a file.
        if word.option_path or (word.option and command != "grep"):
            zsh = word.zsh_glob or word.cuts or ZSH_FLAG.search(word)
            shell = " in zsh" if zsh else ""
            return (
                f"the glob `{word}` can become an option of `{command}`{shell}: a file or folder "
                "name can choose what it writes, runs or reads"
            )
    return ""


def attached_risk(command: str, words: list[Word], worktree: str) -> str:
    """'' when no word can attach a path outside the worktree to a short option, else why one can.

    Which options take a value is not judged, so it may start after the option character, any
    letter or digit that follows, or any later punctuation but `.`, `/` and `~`, also behind the
    letters of an option there. A `sed` script attached to `-e` names no file: `sed_risk()`
    judges it. Nor does a `git commit` message attached to `-m`, which `judge()` leaves out.
    """
    for word in words:
        cluster = SHORT_CLUSTER.match(word)
        script = SED_SHORT.fullmatch(word) if command == "sed" else None
        if not cluster or (script and script[1]):
            continue
        # A value that starts between the first two climbs out only when the first one does.
        starts = [2, cluster.end()]
        for pattern in (SEPARATOR, NESTED_CLUSTER):
            starts += [found.end() for found in pattern.finditer(word, cluster.end())]
        for start in starts:
            why = outside(word[start:], worktree)
            if why:
                return f"`{word}` can attach a path to a short option: {why}"
    return ""


def held_path_risk(command: str, arguments: list[Word], words: list[Word], worktree: str) -> str:
    """'' when no long option or word with no dash holds a path outside the worktree after
    punctuation, else why one can: among `arguments`, and among what zsh passes before an
    exclusion `~` in `words`. The `PLAIN` commands and `sed`, whose options and scripts
    `sed_risk()` judges, take such words literally."""
    if command in PLAIN | {"sed"}:
        return ""
    held = [(word, word, "") for word in arguments]
    held += [
        (left, word, "zsh may pass what is before `~`: ") for word in words for left in word.cuts
    ]
    for text, word, note in held:
        if text.startswith("-") and not text.startswith("--"):
            continue  # a short option: `attached_risk()` judges it
        for pattern in (WORD_SEPARATOR, WORD_CLUSTER):
            for found in pattern.finditer(text):
                value = text[found.end() :]
                why = outside(value[1:] if ANCESTOR.match(value) else value, worktree)
                if why:
                    return f"{note}`{word}` can hold a path after punctuation: {why}"
    return ""


def zsh_path_risk(command: str, words: list[Word], patterns: list[Word], worktree: str) -> str:
    """'' when zsh cannot make a path outside the worktree that was not judged as one: from an
    unchecked `grep` pattern, or from the part of a word before an exclusion `~`."""
    for word in patterns:
        if word.zsh_glob and outside(word, worktree):
            return f"zsh with `extendedglob` can expand the pattern `{word}` to outside files"
    for word in words:
        for left in word.cuts:  # `../x~/../name*` reads as inside, yet zsh passes `../x`
            why = outside(left, worktree) or attached_risk(command, [left], worktree)
            if why:
                return f"zsh may drop `~` and what follows in `{word}` and pass `{left}`: {why}"
    return ""


def redirect_risk(targets: list[Word]) -> str:
    """'' when no target of an output redirect is a glob, else why that is unsure: zsh, unlike
    bash, writes to every file that matches."""
    for word in targets:
        if word.globs or word.zsh_glob:
            return (
                f"the redirect target `{word}` is a glob: zsh can write to every file that "
                "matches it"
            )
    return ""


def reread_risk(targets: list[Word]) -> str:
    """'' when no target of `>&` is quoted, else why that is unsure: bash takes `>&word` as
    `&>word` and expands the word, already unquoted, a second time. An unquoted target reads the
    same both times, so the other rules judged it."""
    for word in targets:
        if word.quoted:
            return (
                f"bash expands the `>&` target `{word}` a second time, so what the line quotes or "
                "escapes there can run a command or name another file"
            )
    return ""


def substitutions(text: str) -> list[str]:
    """The text inside each `$(...)` and pair of backticks in `text`, nested ones included.

    Looser than bash: a `)` or backtick that bash would read as quoted still ends one, and an
    unclosed one runs to the end. It is read as shell text again, so the policy judges it alone.
    """
    found = text.split("`")[1::2]
    for start in (m.end() for m in re.finditer(r"\$\(", text)):
        depth, end = 1, start
        while end < len(text) and depth:
            depth += {"(": 1, ")": -1}.get(text[end], 0)
            end += 1
        found.append(text[start : end - 1 if depth == 0 else end])
    return found


def shell_text(text: str, n: int, closer: str, found: list[str], depth: int) -> tuple[str, int]:
    """Read `text` as bash does from `n` to the end, or to the `)` that is the `closer` of a `$(`.

    Returns what was read, with each substitution in it as `_`, and where reading stopped. Adds to
    `found` the command lines that bash runs from those substitutions, nested ones included: not
    those in single quotes, after a backslash or in a comment. Heredocs are not read.
    """
    out, quote, parens = [], "", 0
    while n < len(text):
        char = text[n]
        if quote == "'":
            quote = "" if char == "'" else quote
        elif char == "\\":
            out.append("" if text[n + 1 : n + 2] == "\n" else text[n : n + 2])
            n += 2
            continue
        elif text.startswith("$$", n):  # a process number: what follows it starts nothing
            out.append("$$")
            n += 2
            continue
        elif char == "`" and depth < NEST_LIMIT:
            raw = BACKTICKED.match(text, n + 1)[0]
            inner = re.sub(r'\\([$`\\"])' if quote else r"\\([$`\\])", r"\1", raw)
            found += shell_text(inner, 0, "", found, depth + 1)[0].split("\n")
            out.append("_")
            n += len(raw) + 2
            continue
        elif text.startswith("$(", n) and depth < NEST_LIMIT:
            body, n = shell_text(text, n + 2, ")", found, depth + 1)
            found += body.split("\n")
            out.append("_")
            continue
        elif quote:
            quote = "" if char == quote else quote
        elif text.startswith("$'", n):
            quoted = ANSI_C.match(text, n)[0]
            out.append(quoted.replace("\n", " "))
            n += len(quoted)
            continue
        elif char in "'\"":
            quote = char
        elif char == "#" and (not out or out[-1] in (" ", "\t", "\n", ";", "&", "|", "(", ")")):
            end = text.find("\n", n)
            n = end if end >= 0 else len(text)
            continue
        elif char == "(":
            parens += 1
        elif char == ")" and closer:
            if not parens:
                return "".join(out), n + 1
            parens -= 1
        out.append(" " if quote and char == "\n" else char)  # a newline left ends a command
        n += 1
    return "".join(out), n


def denied(settings_: dict, lines: list[str], worktree: str) -> tuple[str, str, str]:
    """(line, rule, why) for the first of `lines` that holds a command the policy denies, else
    ('', '', ''). A line the policy cannot read is not denied."""
    for line in lines:
        for segment in filter(None, split(PARAMETER.sub("_", line)) or []):
            verdict, rule, why = judge(settings_, segment, worktree, [])
            if verdict == "deny":
                return line.strip(), rule, why
    return "", "", ""


def substitution_risk(settings_: dict, targets: list[Word], worktree: str) -> tuple[str, str]:
    """(rule, why) when a target of `>&` hides a command substitution that the policy denies,
    else ('', '').

    The target is the word as the first reading left it, so `'$''(git push)'` is `$(git push)`
    here, which `split()` never saw in the line. bash expands it a second time and runs what it
    holds. Each such command is judged like a line of its own, but only a deny counts: one the
    policy cannot read, or does not deny, stays with `reread_risk()`, which escalates it.
    """
    for word in targets:
        bodies = substitutions(word)  # looser than bash about quotes, but loses nested ones
        shell_text(word, 0, "", bodies, 0)
        _, rule, why = denied(settings_, bodies, worktree)
        if rule:
            return rule, (
                f"the `>&` target `{word}` hides a command substitution that bash expands "
                f"a second time and runs, and it {why}"
            )
    return "", ""


def line_risk(settings_: dict, command: str, worktree: str) -> tuple[str, str]:
    """(rule, why) when a line with `$(` or a backtick holds a denied command, in a substitution
    that bash runs or outside them all, else ('', '').

    Only what bash runs counts, because no answer overrides a deny: a commit message may name a
    denied command in single quotes. A line with a heredoc is not read, as its body can be such
    text too.
    """
    if HEREDOC.search(command) or not OPENER.search(command):
        return "", ""
    bodies: list[str] = []
    rest = shell_text(command, 0, "", bodies, 0)[0]
    outer = OPENER.sub("_", rest).split("\n")  # what is left of them is literal text
    body, rule, why = denied(settings_, bodies, worktree)
    if rule:
        return rule, f"the command substitution `{body}` is denied: {why}"
    line, rule, why = denied(settings_, outer, worktree)
    if rule:
        return rule, f"the line without its substitutions, `{line}`, is denied: {why}"
    try:
        tokens = tokenize(command)
    except ValueError:
        return "", ""
    pairs = zip(tokens, tokens[1:], strict=False)
    targets = [target for sign, target in pairs if sign.operator and sign == ">&"]
    return substitution_risk(settings_, targets, worktree)


def git_option(command: str, word: str, after: str) -> str | None:
    """What the word `word` of `git <command>`, followed by `after`, can do as an option; '' for
    nothing the policy knows of, None for a short option it does not know."""
    options = GIT_LONG[command]
    if word.startswith("--"):
        name, equals, value = word[2:].partition("=")
        if not name or word in GIT_EXACT:
            return ""
        for long, (values, effect) in options.items():
            if long.startswith(name) and (
                values is None or values.fullmatch(value if equals else after)
            ):
                return effect
    elif word.startswith("-") and command in GIT_SHORT:
        risky, flags, valued = GIT_SHORT[command]
        for letter in word[1:]:
            if letter in risky:
                return options[risky[letter]][1]
            if letter in valued or not letter.isalnum():
                break
            if letter not in flags:
                return None
    return ""


def git_risk(words: list[Word]) -> str:
    """'' when no typed option lets this git command write a file, rewrite history, run a
    program or skip hooks, else why one can.

    Looser than git: every later word that looks like an option counts, also after `--` and where
    it is another option's value. Configuration, hooks and attributes are not judged.
    """
    if words[0] != "git" or len(words) < 2 or words[1] not in GIT_LONG:
        return ""
    command = words[1]
    for word, after in zip(words[2:], [*words[3:], ""], strict=False):
        effect = git_option(command, word, after)
        if effect is None:
            return f"the `git {command}` option `{word}` is not one the policy trusts"
        if not effect and command in ("log", "show") and GIT_SIGNATURE.search(word):
            effect = "run gpg"
        if effect:
            return f"`{word}` can make `git {command}` {effect}"
    return ""


def editor_risk(words: list[Word]) -> str:
    """'' unless `words` are a `git commit` that can start the editor.

    Stricter than git about what stops it, unlike `git_risk()`: a long name counts only in full,
    nothing after `--` counts, nor does the value of another option, and any `--no-` form that
    can take a source back escalates wherever it stands.
    """
    if words[:2] != ["git", "commit"]:
        return ""
    reason = "`git commit` without a message (`-m`, `-F`) or `--no-edit` opens the editor"
    quiet, value = False, False
    for word in words[2:]:
        if value:
            value = False
        elif word in ("--", "--end-of-options"):
            break
        elif word.startswith("--"):
            name, equals, _ = word[2:].partition("=")
            if name.startswith("no-") and any(c.startswith(name[3:]) for c in COMMIT_CANCELS):
                return reason
            source = f"--{name}" in COMMIT_SOURCES
            quiet = quiet or source or word in COMMIT_NO_EDITOR
            value = not equals and (source or any(v.startswith(name) for v in COMMIT_VALUED))
        elif word == "-h":
            quiet = True
        elif word.startswith("-"):
            for end, letter in enumerate(word[1:], 2):
                if letter in "mFC":  # the rest of the word, or the next one, is its value
                    quiet, value = True, end == len(word)
                    break
                quiet = quiet or letter == "z"  # implies a dry run
                if letter not in GIT_SHORT["commit"][1]:
                    break
    return "" if quiet else reason


def changelog_risk(words: list[Word]) -> str:
    """'' unless this is a `ravdo changelog` command, or a glob can make it one: its `accept`
    pins a released section as it stands, which takes a review (RV-241)."""
    if words[0].rsplit("/", 1)[-1] != "ravdo" or len(words) < 2:
        return ""
    if words[1] != "changelog" and not (words[1].globs or words[1].zsh_glob):
        return ""
    return (
        f"`{words[0]} {words[1]}` can accept an edit of a released changelog section: "
        "the reviewer decides that, not the worker"
    )


def scan(command: str, expands: re.Pattern = DOLLAR) -> tuple[str, str]:
    """(`command` with quoted and escaped text masked as `_`, the first live `$` expansion: one
    before a character that `expands` matches, or before an unquoted quote)."""
    bare, dollar, quote, n = [], "", "", 0
    while n < len(command):
        char, after = command[n], command[n + 1 : n + 2]
        if quote != "'" and char == "$" and not dollar:
            if expands.match(after) or (not quote and after in ("'", '"')):
                dollar = char + after
        if char == "\\" and quote != "'":
            bare.append("__")
            n += 2
            continue
        if char == quote:
            quote = ""
        elif not quote and char in "'\"":
            quote = char
        elif not quote:
            bare.append(char)
            n += 1
            continue
        bare.append("_")
        n += 1
    return "".join(bare), dollar


def expansion(command: str) -> str:
    """The first text bash would expand into something the policy did not read, else ''."""
    bare, dollar = scan(command)
    if dollar:
        return dollar
    found = HIDDEN.search(bare)
    return found[0] if found else ""


def mask_globs(command: str) -> str:
    """`command` with each quoted or escaped `*`, `?`, `[`, `{`, `^`, `#` and `~` replaced by
    `_`."""
    pairs = zip(command, scan(command)[0], strict=False)
    return "".join("_" if masked == "_" and char in "*?[{^#~" else char for char, masked in pairs)


def live_globs(command: str) -> str:
    """`mask_globs(command)` where its quoting can be trusted.

    Quoting is not trusted, and the line is returned unchanged, when the policy may misread which
    word `grep` gets as its pattern: beside a live expansion; or when an unquoted glob, which can
    expand into an option such as `-e`, shares the line with a carriage return or a quoted or
    escaped operator. A redirect is no such case: the one bash reads differently, `{v}>out`, never
    leaves a line allowed (`named_redirect()`).
    """
    bare = scan(command)[0]
    pairs = zip(command, bare, strict=False)
    odd = "\r" in command or any(masked == "_" and char in "<>;|&" for char, masked in pairs)
    if expansion(command) or (odd and EXPANDS.search(bare)):
        return command
    return mask_globs(command)


def lex(line: str) -> list[str]:
    lexer = shlex.shlex(line, posix=True, punctuation_chars=True)
    lexer.whitespace_split, lexer.commenters = True, ""
    lexer.whitespace = " \t"  # as in bash, a carriage return is word text (`split` refuses `\n`)
    return list(lexer)


def spaced(command: str) -> str:
    """`command` with a space after each `-` that ends a redirect, where bash ends the word."""
    for found in reversed(list(CLOSE.finditer(scan(command)[0]))):
        command = f"{command[: found.end()]} {command[found.end() :]}"
    return command


def named_redirect(command: str) -> str:
    """The first word bash may take as a redirect's name, else ''."""
    command = spaced(command)
    found = NAMED.search(scan(command)[0])
    return command[found.start() : found.end()] if found else ""


def other_shell_redirect(command: str) -> str:
    """The first unquoted redirect text another shell reads differently from bash, else ''."""
    found = OTHER_SHELL.search(scan(command)[0])
    return found[0] if found else ""


def comment_start(command: str) -> int:
    """Where bash starts to read a comment in `command`, else -1."""
    found = COMMENT.search(scan(command)[0])
    return found.start() if found else -1


def close_comment(command: str) -> str:
    """`command` with the quote that its comment leaves open closed, else ''.

    bash never reads that quote, and a shell that reads the `#` as a word rejects the line, so the
    closed line can be judged in its place. Not with a `!`: interactive zsh can drop a quote with
    it as history expansion, and then run what the quote held. A final backslash would escape the
    added quote.
    """
    if comment_start(command) < 0 or "!" in command or command.endswith("\\"):
        return ""
    return next((command + quote for quote in "'\"" if split(command + quote) is not None), "")


def zsh_equals(command: str) -> str:
    """The first word in which zsh may replace `=name` with the path of a command, else ''.

    That takes an unquoted `=` with text after it which starts the word, also behind empty quotes
    (`""=ls`), or, in an assignment and with the option `magicequalsubst` in any argument, follows
    an unquoted `=` (`--output==ls`) or a later `:`, quoted or not (`A=x:=ls`). Any such `=` after
    `$^`, `$=` or `$~` in its word counts, as zsh may drop all that precedes it (`$^''=ls`).
    """
    bare = scan(command)[0]
    for word in WORD.finditer(bare):
        first = word.start()
        for n in range(first, word.end() - 1):
            if bare[n] != "=":
                continue
            before = command[first:n]
            quotes = EMPTY_QUOTES.search(before).start()  # where the empty quotes before it start
            separated = "=" in bare[first:n] and before.rstrip("\"'").endswith(":")
            leads = not quotes or ZSH_FLAG.search(before)  # `=` may come first in the word
            if leads or bare[first + quotes - 1] == "=" or separated:
                return command[first : word.end()]
    return ""


def zsh_dollar(command: str) -> str:
    """The first live `$` form that zsh expands or drops and bash keeps as text, else ''. For a
    line in which `expansion()` found nothing."""
    return scan(command, ZSH_DOLLAR)[1]


def tokenize(command: str) -> list[Word]:
    """The tokens of a shell line, each marked from how the line quotes it."""
    command = spaced(command)
    # bash reads a number too large for an int as an ordinary word.
    marked = DESCRIPTOR.sub(lambda m: "^" if int(m[0]) < 2**31 else m[0], scan(command)[0])
    # The four lines lex alike: `_`, `^` and the text they replace are ordinary word text.
    lines = (command, live_globs(command), marked, mask_globs(command))
    return [word(*forms) for forms in zip(*map(lex, lines), strict=True)]


def word(text: str, live: str, mark: str, unquoted: str) -> Word:
    """The token `text`, marked from its forms on the four lines that `tokenize()` lexes."""
    flag = ZSH_FLAG.search(text)
    # zsh may drop `$^`, `$=` or `$~` and all before it, so any later glob may come first.
    dropped = bool(flag and ZSH_WILD.search(unquoted, flag.end()))
    wild = ZSH_WILD.search(unquoted)
    cuts = [text[: found.start()] for found in re.finditer("~", unquoted)] if wild else []
    assigned = ASSIGN.match(text)
    return Word(
        text,
        globs=bool(EXPANDS.search(live)),
        operator=text == mark and set(mark) <= OPERATORS,
        descriptor=mark == "^" and text.isdigit(),
        dotdot=bool(DOTDOT.search(NOT_DOTDOT.sub("_", text) if text == mark else unquoted)),
        option=dropped or bool(INTO_OPTION.match(unquoted) or ZSH_INTO_OPTION.match(unquoted)),
        option_path=(dropped and "/" in text)
        or bool(INTO_PATH.match(unquoted) or ZSH_INTO_PATH.match(unquoted)),
        zsh_glob=bool(ZSH_GLOB.search(unquoted)),
        cuts=tuple(cut for cut in cuts if cut),  # a `~` first in its word is a home folder
        # `mark` holds `_` for quoted text, so it starts with `NAME=` only when that is unquoted.
        assigns=bool(assigned) and mark.startswith(text[: assigned.start(2)]),
        # `mark` keeps a character for each quote and backslash that `text` loses.
        quoted=len(mark) > len(text),
    )


def split(command: str) -> list[list[Word]] | None:
    """Simple commands from a shell line; None when it uses syntax the policy cannot judge."""
    if re.search(r"\$\(|`|\$\{|<<|\n", command):
        return None
    try:
        tokens = tokenize(command)
    except ValueError:
        return None
    segments, current = [], []
    for token in tokens:
        if token.operator and token in (";", "&&", "||", "|"):
            segments.append(current)
            current = []
        elif token.operator and token not in REDIRECTS:
            return None
        else:
            current.append(token)
    segments.append(current)
    return segments


def env_risk(word: Word, prefixed: bool) -> str:
    """'' when an allowed line may hold the assignment `word`, which follows `env` if `prefixed`,
    else why not: only the variables and values of `SAFE_ENV` are trusted."""
    name, value = ASSIGN.match(word).groups()
    if not (prefixed or word.assigns):  # `env` reads its words without their quotes
        return (
            f"the shell runs `{word}` as a command: a quoted or escaped name or `=` makes it no "
            "assignment"
        )
    trusted = SAFE_ENV.get(name)
    if trusted is None:
        return (
            f"environment variable {name} is not one the policy trusts: it may make an allowed "
            "command run a program or use another file"
        )
    if not trusted.fullmatch(value):
        return f"the value of {name} is not one the policy trusts"
    if prefixed and (word.globs or word.zsh_glob):  # a file name then chooses the value
        return f"the shell can expand `{word}` into other values for `env`"
    return ""


# The long `git commit` options known to take no value, so that the word after one is not theirs.
# None that `GIT_LONG` names belongs here: the scan must not pass one.
COMMIT_FLAGS = COMMIT_NO_EDITOR | set(
    "--all --quiet --signoff --no-signoff --allow-empty --allow-empty-message --status --no-status "
    "--include --only --reset-author --verify --post-rewrite --no-post-rewrite --no-verbose "
    "--no-gpg-sign".split()
)


def commit_messages(words: list[Word]) -> set[int]:
    """Indexes of the words that are a message of `git commit`: the word after `-m` or
    `--message`, and a whole `--message=..` word.

    Only options that carry their value or are known to take none may come before, so an earlier
    option cannot take that word, nor the `-m` itself, as its value (`-F -m /x`, `--author -m /x`).
    The scan stops at `--`, at any other option and at a message that is not plain text: a glob,
    or a separate word that starts with `-`, may be more than one word, or an option.
    """
    found, n = set(), 2
    while n < len(words):
        word = words[n]
        at, separate = None, False  # the index of the message, and whether it is the next word
        if word.startswith("--message="):
            at = n
        elif word == "--message":
            at, separate = n + 1, True
        elif word.startswith("--"):
            if word not in COMMIT_FLAGS:  # `--` too
                break
        elif word.startswith("-") and word != "-":
            rest = word[1:].lstrip(GIT_SHORT["commit"][1])  # the flags without a value
            if rest == "m":
                at, separate = n + 1, True
            elif rest and not rest.startswith("m"):  # may take the next word as its value
                break
        if at is not None and at < len(words):
            n, message = at, words[at]
            if separate and message.startswith("-"):
                break
            if message.globs or message.zsh_glob or message.option or message.option_path:
                break
            found.add(n)
        n += 1
    return found


def judge(
    settings_: dict, tokens: list[Word], worktree: str, untrusted: list[str]
) -> tuple[str, str, str]:
    """(verdict, rule, reason) for one simple command. For each variable it sets, for its
    output redirects and for an editor it starts, adds to `untrusted` why a line that is
    otherwise allowed must escalate ('' for none)."""
    words, paths, written, reread, redirect = [], [], [], [], ""
    for token in tokens:
        if redirect:
            if ">" in redirect:
                written.append(token)
            if redirect == ">&":  # whatever the descriptor, though bash rereads only for 1
                reread.append(token)
            redirect, paths = "", [*paths, token]
        elif token.operator and token in REDIRECTS:
            redirect = token
            if words and words[-1].descriptor:
                words.pop()
        else:
            words.append(token)
    if redirect:
        return "escalate", "", "a redirect has no target"
    rule, hidden = substitution_risk(settings_, reread, worktree)
    if hidden:  # a denied command: whatever else the line holds, an allow never softens it
        return "deny", rule, hidden
    prefixed = words[:1] == ["env"]
    if prefixed:
        words = words[1:]
        if words[:1] and words[0].startswith("-"):
            return "escalate", "", "env options are not judged"
    env, unset, unsafe = [], "", ""
    while words and ASSIGN.match(words[0]):
        assigned = words.pop(0)
        name, value = ASSIGN.match(assigned).groups()
        if UNSAFE_ENV.match(name):  # a deny below still wins: the name never softens it
            unsafe = unsafe or f"environment variable {name} can change what runs"
        env.append(value)
        untrusted.append(env_risk(assigned, prefixed))
        # zsh globs the words of `env`, and `A=#*` also matches a file `Apt`, which `env` runs
        if prefixed and assigned.zsh_glob and value.startswith("#"):
            unset = f"zsh with `extendedglob` can expand `{assigned}` into what `env` runs"
    untrusted += [redirect_risk(written), reread_risk(reread)]  # under any allow rule
    if not words:
        return "escalate", "", unsafe or "no command"
    skipped = grep_patterns(words) if words[0] == "grep" else set()
    if tokens[0] != "grep":  # behind a prefix (`'X=1' grep`) bash may not run grep
        skipped = {n for n in skipped if not EXPANDS.search(words[n])}
    message = commit_messages(words) if words[:2] == ["git", "commit"] else set()
    arguments = [word for n, word in enumerate(words) if n and n not in skipped | message]
    for value in [*env, *arguments, *paths]:
        why = outside(value, worktree)
        if why:
            return ("escalate" if "unknown" in why else "deny"), "outside the worktree", why
    for rule in settings_["deny"]:
        if matches(rule, words):
            return "deny", rule, f"matches deny rule `{rule}`"
    if unsafe:  # after the deny rules, before every other escalation: the reason stays as it was
        return "escalate", "", unsafe
    glob = next((word for word in words if word.option), None)
    unread = next((words[n] for n in sorted(skipped) if outside(words[n], worktree)), None)
    if glob is not None and unread is not None:  # a file named `-e` makes `unread` a file
        reason = f"the glob `{glob}` can become an option, so `grep` may read `{unread}` as a file"
        return "escalate", "", reason
    if words[0] == "git" and words[1:2] and words[1].startswith("-"):
        return "escalate", "", "git global options are not judged"
    risk = sed_risk(words) if words[0] == "sed" else ""
    risk = risk or changelog_risk(words) or glob_risk(words)
    attached = arguments
    if words[:2] == ["git", "commit"]:  # a message is text, not a path
        attached = [word for word in arguments if not COMMIT_MESSAGE.match(word)]
    risk = risk or attached_risk(words[0], attached, worktree)  # all under any allow rule
    patterns = [words[n] for n in sorted(skipped)]
    risk = risk or unset or zsh_path_risk(words[0], [*words, *paths], patterns, worktree)
    risk = risk or git_risk(words)
    if risk:
        return "escalate", "", risk
    untrusted.append(editor_risk(words))  # like the variables, it keeps every earlier reason
    untrusted.append(held_path_risk(words[0], attached, [*words, *paths], worktree))  # as well
    for rule in settings_["allow"]:
        if matches(rule, words):
            return "allow", rule, f"matches allow rule `{rule}`"
    return "escalate", "", "no allow rule matches"


def classify(cfg: config.Config, command: str, worktree: str = "", whole: bool = True) -> dict:
    """{verdict: allow|deny|escalate, rule, reason} for a shell line. Deny beats allow. `whole`:
    `command` is all of a command, not one of its lines or its description, so its quotes show
    which substitutions bash runs."""
    rules = settings(cfg)
    segments = split(command)
    if segments is None:
        closed = close_comment(command)
        if closed:
            out = classify(cfg, closed, worktree, whole)
            comment = command[comment_start(command) :]  # the reason quotes it as written
            return {**out, "reason": out["reason"].replace(closed[-len(comment) - 1 :], comment)}
        rule, why = line_risk(rules, command, worktree) if whole else ("", "")
        if why:
            return {"verdict": "deny", "rule": rule, "reason": why}
        return {"verdict": "escalate", "rule": "", "reason": "shell syntax the policy cannot judge"}
    if not any(segments):
        return {"verdict": "escalate", "rule": "", "reason": "no command"}
    empty = ("escalate", "", "empty command")
    untrusted: list[str] = []
    results = [judge(rules, seg, worktree, untrusted) if seg else empty for seg in segments]
    for want in ("deny", "escalate"):
        hit = next((r for r in results if r[0] == want), None)
        if hit:
            return {"verdict": hit[0], "rule": hit[1], "reason": hit[2]}
    hidden = expansion(command)  # after the deny rules: an expansion never softens a deny
    if hidden:
        reason = f"the shell expansion `{hidden}` can hide a path"
        return {"verdict": "escalate", "rule": "", "reason": reason}
    glob = next((word for seg in segments for word in seg if word.dotdot), None)
    if glob is not None:
        reason = f"the glob `{glob}` can match `..`"
        return {"verdict": "escalate", "rule": "", "reason": reason}
    name = named_redirect(command)  # judged above as a word: that reading must not allow it
    if name:
        reason = f"`{name}` can be a named redirect, which bash does not pass to the command"
        return {"verdict": "escalate", "rule": "", "reason": reason}
    form = other_shell_redirect(command)  # as above: the bash reading must not allow it
    if form:
        reason = (
            f"another shell reads `{form}` differently from bash, so it may run other words or "
            "open another file"
        )
        return {"verdict": "escalate", "rule": "", "reason": reason}
    word = zsh_equals(command)  # as above
    if word:
        reason = (
            f"zsh may replace an `=name` in `{word}` with the path of a command, so it may run "
            "other words or open another file"
        )
        return {"verdict": "escalate", "rule": "", "reason": reason}
    form = zsh_dollar(command)  # as above
    if form:
        reason = (
            f"zsh may expand or drop `{form}`, which bash keeps as text, so it may run other "
            "words or open another file"
        )
        return {"verdict": "escalate", "rule": "", "reason": reason}
    reason = next(filter(None, untrusted), "")  # last: every verdict and reason above stays
    if reason:
        return {"verdict": "escalate", "rule": "", "reason": reason}
    start = comment_start(command)
    if start >= 0:  # judged above as words: the line without it must be allowed too
        run = classify(cfg, command[:start], worktree)
        if run["verdict"] != "allow":  # never a deny: a shell may read the `#` as a word
            reason = (
                f"bash reads `{command[start:]}` as a comment, and without it the line is not "
                f"allowed: {run['reason']}"
            )
            return {"verdict": "escalate", "rule": "", "reason": reason}
    rule = ", ".join(dict.fromkeys(r[1] for r in results))
    return {"verdict": "allow", "rule": rule, "reason": f"matches allow rule `{rule}`"}


def assess(cfg: config.Config, prompt: Prompt, worktree: str = "") -> dict:
    if prompt.shape == "trust":
        return {
            "verdict": "escalate",
            "rule": "folder trust",
            "reason": "folder-trust belongs to the human (docs: worker folder trust)",
        }
    if not prompt.command:
        return {"verdict": "escalate", "rule": "", "reason": "unrecognized prompt"}
    out = classify(cfg, prompt.command, worktree)
    if out["verdict"] == "deny":
        return out
    lines = prompt.command.splitlines()
    others = [("command line", line) for line in lines] if len(lines) > 1 else []
    if prompt.reason:  # a smuggled second line is judged too
        others.append(("description line", prompt.reason))
    for what, text in others:
        extra = classify(cfg, text, worktree, whole=False)  # prose may hold backticks
        if extra["verdict"] == "deny":
            return {**extra, "reason": f"{what}: {extra['reason']}"}
    if out["verdict"] == "allow" and prompt.choice("once") is None:
        reason = "no plain yes option (switching to auto mode is never chosen)"
        return {"verdict": "escalate", "rule": "", "reason": reason}
    return out


def read_prompt(cfg: config.Config, agent: str) -> Prompt | None:
    return parse(launcher.resolve(cfg).call("read", payload={"worker": agent})["text"])


def send(cfg: config.Config, agent: str, prompt: Prompt, decision: str, verdict: dict) -> str:
    """Type the answer for `decision` (once|always|deny); returns what was done."""
    option = prompt.choice(decision)
    if option is None:
        raise ApprovalError(f"the prompt has no {decision!r} option")
    req = {"worker": agent, "key": option.key}
    if decision == "deny":
        why = verdict["reason"] if verdict["verdict"] == "deny" else "not covered by the policy"
        req["message"] = GUIDANCE.format(what=named(prompt), reason=why, cli=cfg.cli)
    launcher.resolve(cfg).call("answer", payload=req)
    return f"{decision} (key {option.key})"


def unnamed(prompt: Prompt) -> str:
    """What to call a prompt with no parsed command."""
    return "folder-trust prompt" if prompt.shape == "trust" else "unrecognized prompt"


def named(prompt: Prompt) -> str:
    """How a sentence refers to the prompt: its command, else what kind of prompt it is."""
    if prompt.command:
        return f"`{prompt.command}`"
    article = "a" if prompt.shape == "trust" else "an"
    return f"{article} {unnamed(prompt)}"


def blocked_line(cfg: config.Config, agent: str, worktree: str) -> str:
    """The BLOCKED event detail: parsed command and verdict ('' when the pane cannot be read)."""
    try:
        rules = settings(cfg)
        prompt = read_prompt(cfg, agent)
    except ApprovalError as err:
        print(f"ravdo: worker approvals: {err}", file=sys.stderr, flush=True)
        return ""
    except (adapter.AdapterError, OSError):
        return ""
    if prompt is None:
        return ""
    verdict = assess(cfg, prompt, worktree)
    what = prompt.command.replace("\n", "\\n") or unnamed(prompt)
    rule = f" (rule: {verdict['rule']})" if verdict["rule"] and prompt.command else ""
    line = f": {verdict['verdict']} {what[:200]}{rule}"
    decision = {"allow": "once", "deny": "deny"}.get(verdict["verdict"])
    if decision and rules["auto"]:
        try:
            return f"{line} -> answered {send(cfg, agent, prompt, decision, verdict)}"
        except (ApprovalError, adapter.AdapterError, OSError) as err:
            line += f" (auto-answer failed: {err})"
    return f"{line}; run: {cfg.cli} worker approve {agent}"


def parse_args(args: list[str]) -> tuple[str, str | None, bool, str] | None:
    agent, flag, dry, worktree, rest = "", None, False, "", list(args)
    while rest:
        item = rest.pop(0)
        if item in ("--once", "--always", "--deny") and flag is None:
            flag = item[2:]
        elif item == "--dry-run":
            dry = True
        elif item == "--worktree" and rest and not worktree:
            worktree = rest.pop(0)
        elif not item.startswith("-") and not agent:
            agent = item
        else:
            return None
    return (agent, flag, dry, worktree) if agent else None


def show(agent: str, prompt: Prompt, verdict: dict) -> None:
    print(f"worker: {agent}")
    print(f"prompt: {prompt.shape}" + (f" ({prompt.question})" if not prompt.command else ""))
    if prompt.command:
        print(f"command: {prompt.command}")
    if prompt.reason:
        print(f"reason: {prompt.reason}")
    print("options: " + " | ".join(f"{o.number}. {o.label}" for o in prompt.options))
    rule = f" (rule: {verdict['rule']})" if verdict["rule"] else ""
    print(f"verdict: {verdict['verdict']}{rule}: {verdict['reason']}")


def decide(flag: str | None, verdict: dict, prompt: Prompt, rules: dict) -> tuple[str | None, str]:
    """(decision once|always|deny or None to escalate, refusal text)."""
    kind = verdict["verdict"]
    if flag is None:
        return {"allow": "once", "deny": "deny"}.get(kind), ""
    if prompt.shape == "trust":
        return None, "a folder-trust prompt belongs to the human; ravdo never answers it"
    if flag == "deny":
        return "deny", ""
    if kind == "deny":
        return None, (
            f"denied by policy ({verdict['reason']}); change [worker.approvals] deny to allow it"
        )
    if not prompt.command:
        return None, (
            f"--{flag} refused: no parsed command to judge; read the prompt in the worker's pane, "
            "or refuse it with --deny"
        )
    if flag == "always":
        if not rules["always"]:
            return None, "--always needs always = true under [worker.approvals] in ravdo.toml"
        if prompt.choice("always") is None:
            return None, "the prompt has no 'always' option"
    return flag, ""


def main(cfg: config.Config, args: list[str]) -> int:
    parsed = parse_args(args)
    if parsed is None:
        print(f"ravdo: worker: {USAGE}", file=sys.stderr)
        return 2
    agent, flag, dry, worktree = parsed
    try:
        rules = settings(cfg)
        prompt = read_prompt(cfg, agent)
        if prompt is None:
            raise ApprovalError(f"no approval prompt is open for {agent} (it may have moved on)")
        verdict = assess(cfg, prompt, worktree)
        show(agent, prompt, verdict)
        decision, refusal = decide(flag, verdict, prompt, rules)
        if refusal:
            raise ApprovalError(refusal)
        if decision is None:
            why = f" ({prompt.reason})" if prompt.reason else ""
            flags = "--once|--deny" if prompt.command and prompt.choice("once") else "--deny"
            answer = f"{cfg.cli} worker approve {agent} {flags}"
            if prompt.shape == "trust":  # every flag is refused
                answer = "the human uses the worker's pane"
            print(
                f"ESCALATE: {agent} asks to run {named(prompt)}{why}; {verdict['reason']}. "
                f"To answer: {answer}"
            )
            return 0 if dry else ESCALATED
        if dry:
            print(f"dry run: would answer {decision}")
            return 0
        print(f"answered: {send(cfg, agent, prompt, decision, verdict)}")
        return 0
    except (ApprovalError, adapter.AdapterError, OSError) as err:
        print(f"ravdo: worker: {err}", file=sys.stderr)
        return 1

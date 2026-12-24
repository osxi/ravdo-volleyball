"""`ravdo worker approve`: read a worker's approval prompt, apply the policy, answer or escalate.

The pane is read and the answer typed through the launcher's optional `read` and `answer` verbs
(docs/process/worker-approvals.md). Parsing and policy are pure functions of text and config, so
they are tested against fixture panes. Nothing is answered "always" unless the config says so, a
folder-trust prompt is never answered, and a command the deny rules match is never allowed.

The policy judges one simple command and escalates every other line: it is a convenience, and the
OS sandbox is the worker's boundary (ADR-0008). Refuse a form here rather than model a shell.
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

# One simple command: words of plain characters, '...' and "..." without an expansion or escape.
# An unquoted `=` must follow a letter, digit or `_`: zsh replaces the word `=ls` with a path.
# An unquoted `~` after `=` or `:` can become the home folder. A substitution or a heredoc is
# refused also where quotes make it text.
_WORD = r"""(?:[\w@%+,./:-]|(?<![=:])~|(?<=\w)=|'[^'\n\r]*'|"[^"$`\\!\n\r]*")+"""
SIMPLE = re.compile(rf"(?!.*(?:`|\$[({{]|<<))[ \t]*{_WORD}(?:[ \t]+{_WORD})*[ \t]*", re.A)
NOT_SIMPLE = (
    "only one simple command is judged: no chain, pipe, redirect, substitution, variable, glob, "
    "comment, escape or second line"
)

# The options of the allowed commands that the policy trusts. Any other option escalates.
GREP_SHORT = re.compile(r"-[EFGHILPRZabchilnoqrsvwxz]+")
GREP_FLAGS = set(
    "--basic-regexp --extended-regexp --fixed-strings --perl-regexp --ignore-case --invert-match "
    "--word-regexp --line-regexp --count --files-with-matches --files-without-match --text "
    "--only-matching --quiet --silent --no-messages --recursive --dereference-recursive "
    "--line-number --with-filename --no-filename --color".split()
)
GREP_VALUED = re.compile(r"-[ABCm][0-9]+|--(?:color|include|exclude|exclude-dir|max-count)=.*")
WC_OPTION = re.compile(r"-[clmwL]+|--(?:bytes|chars|lines|words|max-line-length)")
_LINES = r"(?:[0-9]+|\$)(?:,(?:[0-9]+|\$))?p"
SED_SCRIPT = re.compile(rf"{_LINES}(?:;{_LINES})*")
_GIT_VIEW = re.compile(
    r"--|-(?:[abcimpswzMC]+|[nU]?[0-9]+|[nSG])"
    r"|--(?:all|cached|check|exit-code|first-parent|follow|graph|merges|name-only|name-status"
    r"|no-color|no-ext-diff|no-merges|no-patch|no-textconv|numstat|oneline|patch|quiet|reverse"
    r"|shortstat|staged|stat|summary)"
    r"|--(?:after|author|before|date|diff-filter|format|grep|max-count|pretty|since|unified|until)"
    r"(?:=.*)?"
)
GIT_OPTIONS = {
    "add": re.compile(r"--|-[nvuAN]+|--(?:all|dry-run|intent-to-add|update|verbose)"),
    "status": re.compile(
        r"--|-[sbz]+|-u(?:no|normal|all)?"
        r"|--(?:branch|ignored|long|porcelain(?:=v[12])?|short|untracked-files(?:=\w+)?)"
    ),
    "diff": _GIT_VIEW,
    "log": _GIT_VIEW,
    "show": _GIT_VIEW,
}
GIT_SIGNATURE = re.compile(r"%[-+ ]?G")  # a `log` or `show` format that runs gpg
COMMIT_FLAG = re.compile(r"-[aqsio]+|--(?:all|allow-empty|quiet|signoff|verify)")
COMMIT_VALUED = re.compile(r"-[aqsio]*[mF]|--message|--file")  # the next word is the value
COMMIT_ATTACHED = re.compile(r"-[aqsio]*m.+|--(?:message|file)=.*")

# Where a path can start inside a word: after punctuation or a space, also behind the letters of
# an option there (`-Wl,-L/x`). A `/` right after one of `ENDS_NAME` ends a folder name instead.
SEPARATOR = re.compile(r"[^\w./~]|_")
CLUSTER = re.compile(r"^-[^\W_]*")
ENDS_NAME = ")]}*?_"
GUIDANCE = (
    "The coordinator declined {what}: {reason}. Do not run it or an equivalent. Stay inside "
    "the worktree and use only {cli} and local git add, commit, status and diff; never push, add "
    "remotes or use the network. If the step is needed, say so under Follow-ups in your handoff "
    "and continue with the rest of the task."
)


class ApprovalError(Exception):
    pass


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


def held_path(word: str, worktree: str) -> str:
    """'' when no path outside the worktree can start inside `word`, else why one can."""
    if word.startswith("-") and not word.startswith("--"):  # which letters take a value is unknown
        attached = re.search(r"/|~|\.\.", word)
        return f"`{word}` can attach a path to a short option" if attached else ""
    for found in SEPARATOR.finditer(word):
        value = word[found.end() :]
        if value.startswith("/") and found[0] in ENDS_NAME:
            continue
        why = outside(value, worktree) or outside(CLUSTER.sub("", value), worktree)
        if why:
            return f"`{word}` can hold a path: {why}"
    return ""


def untrusted(command: str, word: str) -> str:
    return f"the `{command}` option `{word}` is not one the policy trusts"


def read_grep(words: list[str]) -> tuple[set[int], str]:
    """(index of the pattern, '') or (nothing, why the policy cannot tell which word that is)."""
    pattern, n = set(), 1
    while n < len(words):
        word = words[n]
        if re.fullmatch("-[ABCm]", word) and words[n + 1 : n + 2] and words[n + 1].isdigit():
            n += 1
        elif not word.startswith("-"):
            pattern = pattern or {n}
        elif not (GREP_SHORT.fullmatch(word) or word in GREP_FLAGS or GREP_VALUED.fullmatch(word)):
            return set(), untrusted("grep", word)
        n += 1
    return pattern, ""


def read_sed(words: list[str]) -> tuple[set[int], str]:
    """(index of the script, '') or (nothing, why it may do more than print lines)."""
    if words[1:2] != ["-n"] or not SED_SCRIPT.fullmatch("".join(words[2:3])):
        return set(), "only `sed -n` with a script that prints lines (`1,20p`) is trusted"
    option = next((word for word in words[3:] if word.startswith("-")), "")
    return {2}, untrusted("sed", option) if option else ""


def read_commit(words: list[str]) -> tuple[set[int], str]:
    """(indexes of the messages, '') or (nothing, why this `git commit` escalates)."""
    messages, source, n = set(), False, 2
    while n < len(words):
        word = words[n]
        if word == "--":
            option = next((w for w in words[n + 1 :] if w.startswith("-")), "")
            if option:
                return set(), untrusted("git commit", option)
            break
        if COMMIT_VALUED.fullmatch(word):
            n, source = n + 1, True
            if n == len(words) or words[n].startswith("-"):
                return set(), f"the value of the `git commit` option `{word}` is unsure"
            if word.endswith("m") or word == "--message":
                messages.add(n)
        elif COMMIT_ATTACHED.fullmatch(word) or word == "--no-edit":
            source = True
            if word.startswith("--message="):
                messages.add(n)
        elif word.startswith("-") and not COMMIT_FLAG.fullmatch(word):
            return set(), untrusted("git commit", word)
        n += 1
    if not source:
        reason = "`git commit` without a message (`-m`, `-F`) or `--no-edit` opens the editor"
        return set(), reason
    return messages, ""


def read_text(words: list[str]) -> tuple[set[int], str]:
    """(indexes of the words that are text, not paths, '') or (nothing, why that is unsure)."""
    if words[0] == "grep":
        return read_grep(words)
    if words[0] == "sed":
        return read_sed(words)
    if words[:2] == ["git", "commit"]:
        return read_commit(words)
    return set(), ""


def option_risk(words: list[str]) -> str:
    """'' when no option makes this command do more than its allow rule shows, else why one may."""
    if words[0].rsplit("/", 1)[-1] == "ravdo" and words[1:2] == ["changelog"]:
        return (  # `accept` pins a released section as it stands, which takes a review (RV-241)
            f"`{words[0]} changelog` can accept an edit of a released changelog section: "
            "the reviewer decides that, not the worker"
        )
    known, rest = None, words[1:]
    if words[0] == "wc":
        known = WC_OPTION
    elif words[0] == "git" and rest:
        if rest[0].startswith("-"):
            return "git global options are not judged"
        known, rest = GIT_OPTIONS.get(rest[0]), rest[1:]
    if known is None:
        return ""
    command = " ".join(words[: len(words) - len(rest)])
    for word in rest:
        if word.startswith("-") and not known.fullmatch(word):
            return untrusted(command, word)
        if known is _GIT_VIEW and GIT_SIGNATURE.search(word):
            return f"`{word}` can make `{command}` run gpg"
    return ""


def judge(rules: dict, words: list[str], worktree: str) -> tuple[str, str, str]:
    """(verdict, rule, reason) for the words of one simple command."""
    for rule in rules["deny"]:
        if matches(rule, words):
            return "deny", rule, f"matches deny rule `{rule}`"
    if words[0] == "env" or "=" in words[0]:
        return "escalate", "", f"`{words[0]}` can set a variable, and variables are not judged"
    text, risk = read_text(words)
    if risk:  # before the paths: which words are paths is unsure
        return "escalate", "", risk
    arguments = [word for n, word in enumerate(words) if n and n not in text]
    for word in arguments:
        why = outside(word, worktree)
        if why:
            return ("escalate" if "unknown" in why else "deny"), "outside the worktree", why
    risk = option_risk(words)
    risk = risk or next(filter(None, (held_path(word, worktree) for word in arguments)), "")
    if risk:
        return "escalate", "", risk
    for rule in rules["allow"]:
        if matches(rule, words):
            return "allow", rule, f"matches allow rule `{rule}`"
    return "escalate", "", "no allow rule matches"


def classify(cfg: config.Config, command: str, worktree: str = "") -> dict:
    """{verdict: allow|deny|escalate, rule, reason} for a shell line. Deny beats allow."""
    rules = settings(cfg)
    if not command.strip():
        verdict, rule, reason = "escalate", "", "no command"
    elif not SIMPLE.fullmatch(command):
        verdict, rule, reason = "escalate", "", NOT_SIMPLE
    else:
        words = shlex.split(command)
        verdict, rule, reason = (
            judge(rules, words, worktree) if words[0] else ("escalate", "", "no command")
        )
    return {"verdict": verdict, "rule": rule, "reason": reason}


def mentions_denied(cfg: config.Config, text: str, worktree: str) -> bool:
    """Whether a denied command or an outside path stands anywhere in `text`, read loosely."""
    words = re.split(r"[\s;&|()<>`$=]+", re.sub(r"['\"\\]", "", text))
    return any(
        outside(word, worktree) or any(matches(rule, words[n:]) for rule in settings(cfg)["deny"])
        for n, word in enumerate(words)
    )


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
        extra = classify(cfg, text, worktree)
        if extra["verdict"] == "deny":
            return {**extra, "reason": f"{what}: {extra['reason']}"}
    if out["verdict"] == "allow" and mentions_denied(cfg, prompt.reason, worktree):
        reason = "the description may hold a denied command or a path outside the worktree"
        return {"verdict": "escalate", "rule": "", "reason": reason}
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

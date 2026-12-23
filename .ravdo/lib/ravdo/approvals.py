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
ASSIGN = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", re.S)
OPTION = re.compile(r"^[❯›>▶*]?\s*(\d+)[.)]\s+(\S.*)$")
HOTKEY = re.compile(r"\((esc|[a-z])\)\s*$", re.I)
ALWAYS = re.compile(r"don.?t ask again|always|for this session|allow all", re.I)
REASON = re.compile(r"^Reason:\s*(.*)$")
TRUST = re.compile(r"do you trust|trust the (files|contents)|work in this folder", re.I)
BOX = " │┃╭╮╰╯─┌┐└┘├┤\t"
FOOTER_LINES = 3  # lines after the options that still count as a live prompt
REDIRECTS = {">", ">>", "<", ">&", "<&", "<<", "<<<", "&>", "&>>"}
GUIDANCE = (
    "The coordinator declined `{command}`: {reason}. Do not run it or an equivalent. Stay inside "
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
            yes = option.label.lower().startswith("yes")
            no = option.label.lower().startswith("no")
            if (
                (kind == "deny" and no)
                or (kind == "once" and yes and not ALWAYS.search(option.label))
                or (kind == "always" and yes and ALWAYS.search(option.label))
            ):
                return option
        return None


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
    if not prompt.choice("once") or not prompt.choice("deny"):
        return None
    above = [line.strip() for line in lines[: block[0][0]]]
    prompt.question = next((line for line in reversed(above) if line), "")
    near = "\n".join(above[-12:])
    if TRUST.search(near):
        prompt.shape = "trust"
        return prompt
    for n in range(len(above) - 1, -1, -1):
        shell = re.match(r"^\$\s+(.+)$", above[n])
        if shell:
            prompt.shape, prompt.command = "codex", shell.group(1).strip()
            reasons = [m.group(1) for m in map(REASON.match, above) if m]
            prompt.reason = reasons[0].strip() if reasons else ""
            return prompt
        if re.match(r"^Bash command\b", above[n]):
            body = [x for x in above[n + 1 :] if x and not x.lower().startswith("do you want")]
            prompt.shape = "claude"
            prompt.command = body[0] if body else ""
            prompt.reason = " ".join(body[1:])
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


def split(command: str) -> list[list[str]] | None:
    """Simple commands from a shell line; None when it uses syntax the policy cannot judge."""
    if re.search(r"\$\(|`|\$\{|<<|\n", command):
        return None
    lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
    lexer.whitespace_split, lexer.commenters = True, ""
    try:
        tokens = list(lexer)
    except ValueError:
        return None
    segments, current = [], []
    for token in tokens:
        if token in (";", "&&", "||", "|"):
            segments.append(current)
            current = []
        elif set(token) <= set("();&|<>") and token not in REDIRECTS:
            return None
        else:
            current.append(token)
    segments.append(current)
    return segments


def judge(settings_: dict, tokens: list[str], worktree: str) -> tuple[str, str, str]:
    """(verdict, rule, reason) for one simple command."""
    words, paths, skip = [], [], False
    for token in tokens:
        if skip:
            skip, paths = False, [*paths, token]
        elif token in REDIRECTS:
            skip = True
            if words and words[-1].isdigit():
                words.pop()
        else:
            words.append(token)
    if skip:
        return "escalate", "", "a redirect has no target"
    if words[:1] == ["env"]:
        words = words[1:]
        if words[:1] and words[0].startswith("-"):
            return "escalate", "", "env options are not judged"
    env = []
    while words and ASSIGN.match(words[0]):
        name, value = ASSIGN.match(words.pop(0)).groups()
        if UNSAFE_ENV.match(name):
            return "escalate", "", f"environment variable {name} can change what runs"
        env.append(value)
    if not words:
        return "escalate", "", "no command"
    for value in [*env, *words[1:], *paths]:
        why = outside(value, worktree)
        if why:
            return ("escalate" if "unknown" in why else "deny"), "outside the worktree", why
    for rule in settings_["deny"]:
        if matches(rule, words):
            return "deny", rule, f"matches deny rule `{rule}`"
    if words[0] == "git" and words[1:2] and words[1].startswith("-"):
        return "escalate", "", "git global options are not judged"
    for rule in settings_["allow"]:
        if matches(rule, words):
            return "allow", rule, f"matches allow rule `{rule}`"
    return "escalate", "", "no allow rule matches"


def classify(cfg: config.Config, command: str, worktree: str = "") -> dict:
    """{verdict: allow|deny|escalate, rule, reason} for a shell line. Deny beats allow."""
    rules = settings(cfg)
    segments = split(command)
    if segments is None:
        return {"verdict": "escalate", "rule": "", "reason": "shell syntax the policy cannot judge"}
    if not any(segments):
        return {"verdict": "escalate", "rule": "", "reason": "no command"}
    empty = ("escalate", "", "empty command")
    results = [judge(rules, seg, worktree) if seg else empty for seg in segments]
    for want in ("deny", "escalate"):
        hit = next((r for r in results if r[0] == want), None)
        if hit:
            return {"verdict": hit[0], "rule": hit[1], "reason": hit[2]}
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
    if out["verdict"] != "deny" and prompt.reason:  # a smuggled second line is judged too
        extra = classify(cfg, prompt.reason, worktree)
        if extra["verdict"] == "deny":
            return {**extra, "reason": f"description line: {extra['reason']}"}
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
        req["message"] = GUIDANCE.format(command=prompt.command, reason=why, cli=cfg.cli)
    launcher.resolve(cfg).call("answer", payload=req)
    return f"{decision} (key {option.key})"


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
    what = prompt.command or "folder-trust prompt"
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
            what = f"`{prompt.command}`" if prompt.command else "a folder-trust prompt"
            why = f" ({prompt.reason})" if prompt.reason else ""
            print(
                f"ESCALATE: {agent} asks to run {what}{why}; {verdict['reason']}. "
                f"To answer: {cfg.cli} worker approve {agent} --once|--deny"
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

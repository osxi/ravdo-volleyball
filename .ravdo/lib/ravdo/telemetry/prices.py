"""`ravdo telemetry prices [--apply]`: refresh local prices from the public pages.

This is the one place ravdo makes a network call, and only when asked. A page whose layout no
longer matches is reported and its provider's prices are left alone; the other provider's
prices can still be applied, and the exit status is 1. Applied refreshes override the shipped
seed and survive upgrades.
"""

import json
import os
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

from .. import lock
from . import store

PRICES_FILE = Path(__file__).resolve().parents[3] / "data" / "telemetry_prices.json"
PAGES = {
    "claude": "https://platform.claude.com/docs/en/about-claude/pricing",
    "openai": "https://developers.openai.com/api/docs/pricing",
}
RATES = ("input", "output", "cache_read", "cache_write", "cache_write_long")
UNIT = "USD per million tokens"
MAX_PAGE_BYTES = 16_000_000

CLAUDE_HEADER = ["Name", "Input", "Output", "5m writes", "1h writes", "Hits and refreshes"]
OPENAI_HEADER = ["Model", "Input", "Output", "Cached input", "30m write", "12h write"]
CLAUDE_NAME = re.compile(r"^Claude ([A-Z][a-z]+) (\d+(?:\.\d+)?)")
CLAUDE_PRICE = re.compile(r"^\$(\d+(?:\.\d+)?) / MTok")
# A cell with two context lengths is costed at the short one: telemetry has no request sizes.
OPENAI_PRICE = re.compile(r"^(Short )?\$(\d+(?:\.\d+)?)(?(1) Long \$\d+(?:\.\d+)?)$")
OPENAI_NAME = re.compile(r"^[a-z0-9][a-z0-9.\-]*$")


class PriceError(Exception):
    """A pricing page no longer has the layout the parser knows."""


class Tables(HTMLParser):
    """Every table as rows of whitespace-normalized cell text."""

    def __init__(self):
        super().__init__()
        self.tables: list[list[list[str]]] = []
        self.rows: list[list[str]] | None = None
        self.row: list[str] | None = None
        self.cell: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.rows = []
        elif tag == "tr" and self.rows is not None:
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None and self.row is not None:
            self.row.append(" ".join("".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.row is not None and self.rows is not None:
            self.rows.append(self.row)
            self.row = None
        elif tag == "table" and self.rows is not None:
            self.tables.append(self.rows)
            self.rows = None

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)


def table_rows(html: str, header: list[str]) -> list[list[str]]:
    """The rows below `header` in the first table that has that exact header row."""
    parser = Tables()
    parser.feed(html)
    for rows in parser.tables:
        for i, row in enumerate(rows):
            if row == header:
                body = rows[i + 1 :]
                end = next((n for n, r in enumerate(body) if len(r) == 1), len(body))
                return body[:end]
    raise PriceError(f"no table with the columns {', '.join(header)}")


def money(cell: str, pattern: re.Pattern, what: str) -> float:
    m = pattern.match(cell)
    if not m:
        raise PriceError(f"{what}: cannot read the price {cell!r}")
    return float(m.group(m.re.groups))  # the price is each pattern's last group


def parse_claude(html: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for row in table_rows(html, CLAUDE_HEADER):
        if len(row) == len(CLAUDE_HEADER) - 1 and row[0].startswith("$"):
            continue  # long-prompt tier of the model above; the base rate stays
        name = CLAUDE_NAME.match(row[0]) if len(row) == len(CLAUDE_HEADER) else None
        if not name:
            raise PriceError(f"unrecognized row {row[:1]}")
        label = f"Claude {name.group(1)} {name.group(2)}"
        key = label.lower().replace(" ", "-").replace(".", "-")
        cells = [money(c, CLAUDE_PRICE, label) for c in row[1:]]
        if key in out:
            raise PriceError(f"{label} appears twice")
        out[key] = {
            "name": label,
            "input": cells[0],
            "output": cells[1],
            "cache_read": cells[4],
            "cache_write": cells[2],
            "cache_write_long": cells[3],
        }
    if not out:
        raise PriceError("the table has no model rows")
    return out


def parse_openai(html: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for row in table_rows(html, OPENAI_HEADER):
        if len(row) != len(OPENAI_HEADER) or not OPENAI_NAME.match(row[0]):
            raise PriceError(f"unrecognized row {row[:1]}")
        cells = [None if c == "-" else money(c, OPENAI_PRICE, row[0]) for c in row[1:]]
        if row[0] in out:
            raise PriceError(f"{row[0]} appears twice")
        if cells[0] is None or cells[1] is None:
            raise PriceError(f"{row[0]} has no input or output price")
        out[row[0]] = dict(zip(RATES, cells, strict=True))
    if not out:
        raise PriceError("the table has no model rows")
    return out


PARSERS = {"claude": parse_claude, "openai": parse_openai}


def fetch(url: str) -> str:
    # Imported here: it is about a fifth of the CLI's start-up time and only this call needs it.
    import urllib.request

    req = urllib.request.Request(url, headers={"User-Agent": "ravdo-telemetry-prices"})
    with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310 - fixed https URLs
        return resp.read(MAX_PAGE_BYTES).decode("utf-8", errors="replace")


def today() -> str:
    return store.now()[:10]


def local_file() -> Path:
    return PRICES_FILE.with_name(Path(lock.LOCAL_PRICES).name)


def load() -> dict:
    path = local_file() if local_file().exists() else PRICES_FILE
    return json.loads(path.read_text(encoding="utf-8"))


def models() -> dict:
    """Local model rates (seeded until refreshed), or nothing when missing or unreadable."""
    try:
        found = load()["models"]
    except (OSError, ValueError, KeyError):
        return {}
    return found if isinstance(found, dict) else {}


def rate_of(table: dict, model: str) -> dict | None:
    """Prefer exact prices, then strip a compact or ISO date suffix from a session id."""
    rate = table.get(model)
    if model not in table:
        base = re.sub(r"-(?:[0-9]{8}|[0-9]{4}-[0-9]{2}-[0-9]{2})$", "", model)
        rate = table.get(base)
    return rate if isinstance(rate, dict) else None


def cost(table: dict, tokens: dict, model: str) -> float | None:
    """API-equivalent USD for token counts, or None when the model has no price.

    Cache writes use their TTL rate; legacy aggregate-only counts use the short rate.
    """
    if not any(tokens.values()):
        return 0.0
    rate = rate_of(table, model)
    if rate is None:
        return None
    try:
        return sum(tokens.get(k, 0) * rate[k] for k in RATES if tokens.get(k, 0)) / 1e6
    except (KeyError, TypeError):
        return None


def gather(get) -> tuple[dict[str, dict], dict[str, str]]:
    """Model id -> record from each page that reads, and provider -> why its page did not."""
    found: dict[str, dict] = {}
    failed: dict[str, str] = {}
    for provider, url in PAGES.items():
        try:
            html = get(url)
        except (OSError, ValueError) as err:
            failed[provider] = f"cannot fetch {url}: {err}"
            continue
        try:
            rows = PARSERS[provider](html)
        except PriceError as err:
            failed[provider] = f"{url} no longer parses ({err})"
            continue
        for key, rec in rows.items():
            found[key] = {"provider": provider, **rec, "source": url}
    return found, failed


def merge(current: dict, found: dict, date: str, unread=()) -> tuple[dict, list[str]]:
    """The models table after applying `found`, and one line per difference."""
    models, lines = dict(current), []
    for key, rec in sorted(found.items()):
        old = current.get(key)
        if old is None:
            models[key] = {**rec, "effective": date}
            lines.append(f"new      {key} ({rec['source']})")
            lines.append(
                "         " + ", ".join(f"{r} {rec[r]}" for r in RATES if rec[r] is not None)
            )
            continue
        diffs = [
            f"{k} {old.get(k)} -> {rec.get(k)}"
            for k in (*RATES, "source")
            if old.get(k) != rec.get(k)
        ]
        if diffs:
            models[key] = {**rec, "effective": date}
            lines.append(f"changed  {key}: " + ", ".join(diffs))
    lines += [
        f"kept     {key} is not on the page any more"
        for key in sorted(set(current) - set(found))
        if current[key].get("provider") not in unread
    ]
    return models, lines


def write(models: dict) -> None:
    path = local_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    doc = {"unit": UNIT, "models": models}
    tmp.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def main(args: list[str], get=None) -> int:
    if args not in ([], ["--apply"]):
        print("usage: ravdo telemetry prices [--apply]", file=sys.stderr)
        return 2
    found, failed = gather(get or fetch)
    for provider, why in failed.items():
        print(f"ravdo: {provider}: {why}", file=sys.stderr)
    if len(failed) == len(PAGES):
        print("ravdo: nothing was written", file=sys.stderr)
        return 1
    for provider in failed:
        print(f"ravdo: {provider} prices were not updated", file=sys.stderr)
    status = 1 if failed else 0
    try:
        current = load()["models"]
    except (OSError, ValueError, KeyError):
        current = {}
    models, lines = merge(current, found, today(), failed)
    changed = any(not line.startswith(("kept", " ")) for line in lines)
    read = len(PAGES) - len(failed)
    print(f"{len(found)} model(s) on {read} of {len(PAGES)} pages, {today()}")
    print("\n".join(lines))
    if not changed:
        print("up to date" if not lines else "up to date (nothing to write)")
        return status
    if args:
        write(models)
        print(f"wrote {local_file()}")
    else:
        print("proposal only; run `ravdo telemetry prices --apply` to write it")
    return status

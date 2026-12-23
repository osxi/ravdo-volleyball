"""Enforce configured physical line budgets for hotspot files."""

from .config import Config


def main(cfg: Config) -> int:
    hits = 0
    for rel, budget in sorted(cfg.get("hotspots", "files", default={}).items()):
        if not isinstance(budget, int) or isinstance(budget, bool) or budget < 0:
            print(f"{rel}: hotspot budget must be a nonnegative integer")
            hits += 1
            continue
        try:
            size = len((cfg.root / rel).read_text(encoding="utf-8").splitlines())
        except (OSError, UnicodeError):
            print(f"{rel}: cannot read hotspot (budget {budget})")
            hits += 1
            continue
        if size > budget:
            print(f"{rel}: {size} lines exceeds budget {budget}")
            hits += 1
    print(f"hotspots: {hits} budget issue(s)" if hits else "hotspots: clean")
    return int(hits > 0)

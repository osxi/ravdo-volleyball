"""Release version parsing and comparison (dotted integers, e.g. 0.12.3)."""

from pathlib import Path


def installed() -> str:
    """The version of the framework that runs this."""
    return (Path(__file__).resolve().parents[2] / "VERSION").read_text(encoding="utf-8").strip()


def parse(version: str) -> tuple[int, ...]:
    try:
        parts = tuple(int(p) for p in version.strip().split("."))
    except ValueError:
        parts = ()
    if not parts:
        raise ValueError(f"not a release version: {version!r}")
    return parts


def compare(a: str, b: str) -> int:
    """Negative when a < b, zero when equal, positive when a > b."""
    pa, pb = parse(a), parse(b)
    width = max(len(pa), len(pb))
    pa, pb = pa + (0,) * (width - len(pa)), pb + (0,) * (width - len(pb))
    return (pa > pb) - (pa < pb)

"""Release version parsing and comparison (dotted integers, e.g. 0.12.3)."""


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

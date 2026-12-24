"""Project records into the board's existing path-based records-sync contract.

Stores may provide a local path; otherwise this bridge renders disposable copies under
reports/records in the workflow root. A missing view is not stale (check passes on a fresh clone;
sync writes it). Canonical storage and its index remain entirely the store's responsibility.
"""

from . import board_backend


def project(store, check: bool, missing_only: bool = False) -> dict:
    """Bring the board's views up to date, or `check` them. missing_only makes what is not there
    and reads nothing else; only the bundled board knows it (record_links.make)."""
    root = store.home  # the board reads the paths from here too
    wanted, problems, changes = [], [], 0
    for rec in store.call("list")["records"]:
        view = {key: rec[key] for key in ("kind", "id", "number", "title")}
        if "path" in rec:
            view["path"] = rec["path"]
        else:
            view["path"] = f"reports/records/{rec['id']}.md"
            path = root / view["path"]
            if missing_only and path.is_file():
                wanted.append(view)
                continue
            full = store.call("get", rec["id"])["record"]
            text = f"# {rec['title']}\n\nStatus: {rec['status']}\n\n{full['body']}"
            if check and not path.is_file():
                pass  # gitignored and disposable: a fresh clone has none until sync
            elif not path.is_file() or path.read_text(encoding="utf-8") != text:
                if check:
                    problems.append(
                        f"stale record view {view['path']} (run: .ravdo/ravdo records sync)"
                    )
                else:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(text, encoding="utf-8")
                    changes += 1
        wanted.append(view)
    result = board_backend.resolve(store.cfg).call(
        "records-sync",
        *(["--check"] if check else ["--missing"] if missing_only else []),
        payload={"records": wanted},
    )
    return (
        {"problems": problems + result["problems"]}
        if check
        else {"changes": changes + result["changes"]}
    )

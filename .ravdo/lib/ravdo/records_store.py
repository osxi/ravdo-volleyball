"""Select the records profile through ADR-0007's shared transport."""

from pathlib import Path

from . import adapter, config, markdown_records, plugins, recordshape

DEFAULT = "markdown-files"
TIMEOUT = 120
RESULTS = {
    "list": {"records": list},
    "get": {"record": dict},
    "create": {"record": dict},
    "validate": {"problems": list},
    "sync": {"changes": int},
}


class Store(adapter.Adapter):
    def __init__(self, cfg, name, path, in_process=False):
        super().__init__(
            cfg,
            "records",
            name,
            path,
            required=recordshape.VERBS,
            results=RESULTS,
            extra={"paths": list},
            timeout=TIMEOUT,
        )
        self.in_process = in_process

    def exchange(self, verb, args, payload):
        if self.in_process:
            return markdown_records.handle(self.cfg, verb, args, payload or {})
        return super().exchange(verb, args, payload)

    def call(self, verb, *args, payload=None):
        out = super().call(verb, *args, payload=payload)
        found = (
            out.get("records", [])
            if verb == "list"
            else ([out["record"]] if verb in ("get", "create") else [])
        )
        seen = set()
        for rec in found:
            bad = recordshape.problems(rec, body=verb != "list")
            if bad:
                raise self.fail(verb, "; ".join(bad))
            if rec["id"] in seen:
                raise self.fail(verb, "duplicate record id")
            seen.add(rec["id"])
        if verb == "validate" and not all(isinstance(p, str) for p in out["problems"]):
            raise self.fail(verb, "problems must be text")
        if verb == "sync" and (type(out["changes"]) is not int or out["changes"] < 0):
            raise self.fail(verb, "changes must be a nonnegative integer")
        if "index" in out and not recordshape.relative_path(out["index"]):
            raise self.fail(verb, "index must be a project-relative path")
        if "created" in out and (
            not isinstance(out["created"], list)
            or not all(recordshape.relative_path(p) for p in out["created"])
        ):
            raise self.fail(verb, "created must be a list of project-relative paths")
        return out


def resolve(cfg: config.Config) -> Store:
    value = cfg.get("records", "store", default=DEFAULT)
    if not isinstance(value, str) or not value:
        raise adapter.AdapterError(
            "records store must be an adapter name or executable path", "records"
        )
    name, path = adapter.locate(cfg, "records", value)
    return Store(
        cfg,
        name,
        path,
        in_process=value == DEFAULT and path == plugins.BUNDLED / f"ravdo-records-{DEFAULT}",
    )


def for_root(root: Path) -> Store:
    cfg = (
        config.load(root)
        if (root / config.CONFIG_NAME).is_file()
        else config.Config(root, config.DEFAULTS)
    )
    return resolve(cfg)

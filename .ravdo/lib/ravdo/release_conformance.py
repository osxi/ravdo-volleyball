"""Reusable release suite: synthetic targets only, no network or real publication tools."""

import json
import sys
import tempfile
from pathlib import Path

from . import adapter, adapter_conformance, config, release


def checks(s):
    req = {"version": "v0.0.0-synthetic", "target": "synthetic://local"}
    plan = {**req, "actions": ["Synthetic local publication"]}

    def planning():
        def read():
            nonlocal plan
            plan = s.call("plan", payload=req)["plan"]

        adapter_conformance.unchanged(s, read)

    def unauthorized():
        def refuse():
            for value in (None, False, "true", 1):
                payload = {"plan": plan, "authorized": value}
                s.fails("publish", payload=payload)
                # Prove the executable independently enforces the gate too.
                rc, out = s.backend.exchange("publish", [], payload)
                assert rc == 1 and out.get("error") and out.get("code") == "invalid-input", out

        adapter_conformance.unchanged(s, refuse)

    def publish():
        payload = {"plan": plan, "authorized": True}
        if s.backend.capabilities()["publishes"]:
            assert s.call("publish", payload=payload)["published"] is True
        else:

            def refuse():
                try:
                    s.call("publish", payload=payload)
                except adapter.AdapterError as err:
                    assert err.code == "unavailable", err
                else:
                    raise AssertionError("plan-only adapter published")

            adapter_conformance.unchanged(s, refuse)

    def failure():
        def refuse():
            failed_plan = {**plan, "target": "synthetic://failure"}
            s.fails("publish", payload={"plan": failed_plan, "authorized": True})

        adapter_conformance.unchanged(s, refuse)

    def invalid():
        def refuse():
            for verb, payload in (
                ("plan", {}),
                ("plan", {"version": 1, "target": "synthetic://local"}),
                ("publish", {"plan": {}, "authorized": True}),
                ("publish", {"plan": {**plan, "actions": []}, "authorized": True}),
            ):
                rc, out = s.backend.exchange(verb, [], payload)
                assert rc == 1 and out.get("error") and out.get("code") == "invalid-input", out

        adapter_conformance.unchanged(s, refuse)

    adapter_conformance.first(s)
    for name, test in (
        ("plan changes nothing", planning),
        ("unauthorized publish changes nothing", unauthorized),
        ("authorized publication or plan-only refusal", publish),
        ("publication failure is visible", failure),
        ("invalid input changes nothing", invalid),
    ):
        s.check(name, test)
    adapter_conformance.last(s)


def run(value, cfg=None):
    cfg = cfg or config.Config(Path.cwd(), config.DEFAULTS)
    selected = release.resolve(
        config.Config(cfg.root, config.merge(cfg.data, {"release": {"adapter": value}}))
    )
    with tempfile.TemporaryDirectory(prefix="ravdo-release-conformance-") as tmp:
        root = Path(tmp).resolve()
        # Select the same executable through the normal resolution path in the scratch project.
        (root / "ravdo.toml").write_text(
            '[project]\nname = "conformance"\nprefix = "CF"\n[release]\n'
            f"adapter = {json.dumps(selected.path.as_posix())}\n",
            encoding="utf-8",
        )
        suite = adapter_conformance.Suite(release.resolve(config.load(root)))
        checks(suite)
        return suite.results


def main(cfg, args):
    if len(args) > 1:
        print("usage: ravdo release conformance [name|path]", file=sys.stderr)
        return 2
    value = args[0] if args else cfg.get("release", "adapter", default=release.DEFAULT)
    try:
        results = run(value, cfg)
    except (adapter.AdapterError, OSError) as err:
        print(f"ravdo: {err}", file=sys.stderr)
        return 1
    for name, ok, detail in results:
        print(f"{'ok      ' if ok else 'FAILED  '}{name}" + (f": {detail}" if not ok else ""))
    passed = sum(ok for _, ok, _ in results)
    print(f"release conformance: {passed} of {len(results)} passed")
    return int(passed != len(results))

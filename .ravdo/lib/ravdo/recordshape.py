"""Protocol 1 records profile: metadata independent of a store's layout."""

from pathlib import PurePosixPath

KINDS = ("adr", "cdr", "cir")
STATUSES = {"proposed", "accepted", "superseded", "deprecated", "rejected"}
VERBS = ("capabilities", "list", "get", "create", "validate", "sync")


def identifier(kind: str, number: int) -> str:
    return f"{'doc' if kind == 'cir' else 'decision'}-{kind}-{number}"


def label(record: dict) -> str:
    return f"{record['kind'].upper()}-{record['number']:04d}"


def relative_path(value) -> bool:
    return (
        isinstance(value, str)
        and bool(value)
        and "\\" not in value
        and not PurePosixPath(value).is_absolute()
        and ".." not in PurePosixPath(value).parts
    )


def problems(record, body: bool = False) -> list[str]:
    if not isinstance(record, dict):
        return ["record must be an object"]
    bad = []
    kind, number = record.get("kind"), record.get("number")
    if kind not in KINDS or type(number) is not int or number < 1:
        return ["record needs a known kind and positive integer number"]
    if record.get("id") != identifier(kind, number):
        bad.append("record id disagrees with kind/number")
    if not isinstance(record.get("title"), str) or not record["title"].strip():
        bad.append("record title must be nonempty text")
    if not isinstance(record.get("date"), str):
        bad.append("record date must be text")
    if not isinstance(record.get("status"), str) or record["status"] not in (
        STATUSES if kind != "cir" else {""}
    ):
        bad.append("record status is invalid")
    if body and not isinstance(record.get("body"), str):
        bad.append("record body must be text")
    if "path" in record and not relative_path(record["path"]):
        bad.append("record path must be project-relative without traversal")
    return bad


def validate_create(payload: dict) -> None:
    if payload.get("kind") not in KINDS:
        raise ValueError("kind must be adr, cdr or cir")
    if (
        not isinstance(payload.get("title"), str)
        or not payload["title"].strip()
        or any(c in payload["title"] for c in "\r\n")
    ):
        raise ValueError("title must be nonempty single-line text")
    for key in ("body", "date", "prefix", "cir_draft"):
        if key in payload and not isinstance(payload[key], str):
            raise ValueError(f"{key} must be text")
    if "cir_draft" in payload and (payload["kind"] != "cir" or "body" in payload):
        raise ValueError("cir_draft requires kind cir and no body")
    allowed = {""} if payload["kind"] == "cir" else STATUSES
    if "status" in payload and (
        not isinstance(payload["status"], str) or payload["status"] not in allowed
    ):
        raise ValueError("invalid record status")

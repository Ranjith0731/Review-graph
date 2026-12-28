"""The critic: no finding reaches a person unless it points at a real changed line."""

import re

from .diff import ChangedFile
from .rules import COMMENT, SEVERITIES


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text)


def verify(findings: list[dict], files: list[ChangedFile]) -> tuple[list[dict], list[dict]]:
    """Split findings into (kept, dropped). Every dropped item carries a reason."""
    added = {f["path"]: {item["line"]: item["text"] for item in f["added"]} for f in files}
    tests = {f["path"] for f in files if f["is_test"]}
    kept: dict[tuple, dict] = {}
    dropped: list[dict] = []

    def drop(finding, reason):
        dropped.append({**finding, "reason": reason})

    for finding in findings:
        lines = added.get(finding["path"])
        if lines is None:
            drop(finding, "file is not in this diff")
        elif finding["line"] not in lines:
            drop(finding, "line was not changed in this diff")
        elif not finding["evidence"] or _squash(finding["evidence"]) not in _squash(lines[finding["line"]]):
            drop(finding, "quoted code does not match the line")
        elif COMMENT.match(lines[finding["line"]]):
            drop(finding, "line is a comment")
        elif finding["rule"] == "hardcoded-secret" and finding["path"] in tests:
            drop(finding, "credential is a test fixture")
        else:
            key = (finding["path"], finding["line"], finding["rule"])
            if key in kept:
                drop(finding, "duplicate")
            else:
                kept[key] = finding

    ordered = sorted(kept.values(), key=lambda f: (-SEVERITIES.index(f["severity"]), f["path"], f["line"]))
    return [{**f, "id": f"F{i}"} for i, f in enumerate(ordered, 1)], dropped

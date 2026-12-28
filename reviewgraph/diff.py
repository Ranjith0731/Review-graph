"""Parse a unified git diff into the lines a reviewer is allowed to comment on."""

import re
from typing import TypedDict

LANGS = {
    ".py": "python", ".java": "java", ".js": "js", ".jsx": "js",
    ".ts": "js", ".tsx": "js", ".cs": "csharp", ".sql": "sql",
}
HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")
TEST_PATH = re.compile(r"(^|/)(tests?|__tests__|spec)/|(_test|\.test|\.spec|Tests?)\.\w+$|(^|/)test_")


class Line(TypedDict):
    line: int
    text: str


class ChangedFile(TypedDict):
    path: str
    lang: str
    is_test: bool
    added: list[Line]


def parse_diff(diff: str) -> list[ChangedFile]:
    files: list[ChangedFile] = []
    current: ChangedFile | None = None
    new_line = 0
    in_hunk = False
    for raw in diff.splitlines():
        if raw.startswith("diff --git"):
            current, in_hunk = None, False
        elif raw.startswith("+++ ") and not in_hunk:
            path = raw[4:].split("\t")[0].strip()
            if path == "/dev/null":  # deleted file: nothing new to review
                current = None
                continue
            path = path.removeprefix("b/")
            ext = path[path.rfind("."):] if "." in path else ""
            current = {
                "path": path,
                "lang": LANGS.get(ext, "other"),
                "is_test": bool(TEST_PATH.search(path)),
                "added": [],
            }
            files.append(current)
        elif match := HUNK.match(raw):
            new_line, in_hunk = int(match.group(1)), True
        elif in_hunk and current is not None:
            if raw.startswith("+"):
                current["added"].append({"line": new_line, "text": raw[1:]})
                new_line += 1
            elif raw.startswith("-") or raw.startswith("\\"):
                continue
            else:
                new_line += 1
    return files

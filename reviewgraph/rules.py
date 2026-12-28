"""Deterministic checks. They run without an API key and back up the LLM reviewers."""

import re
from dataclasses import dataclass

from .diff import ChangedFile

COMMENT = re.compile(r"^\s*(#|//|/\*|\*|--|<!--)")
SEVERITIES = ["low", "medium", "high", "critical"]


@dataclass(frozen=True)
class Rule:
    id: str
    agent: str
    severity: str
    langs: tuple[str, ...]  # empty means every language
    pattern: re.Pattern
    title: str
    fix: str


def _r(id, agent, severity, langs, pattern, title, fix):
    return Rule(id, agent, severity, tuple(langs.split()), re.compile(pattern), title, fix)


SQL = r"(?i:select|insert\s+into|update|delete\s+from)\b"

RULES = [
    _r("hardcoded-secret", "security", "critical", "",
       r"""(?i)(password|passwd|secret|api_?key|access_?token)\w*["']?\s*[:=]\s*["'][^"'\s$<{]{8,}["']""",
       "Hard-coded credential", "Read it from an environment variable or a secret manager, and rotate this value."),
    _r("sql-injection", "security", "high", "",
       rf"""["']\s*{SQL}[^"']*["']?[^"']*["']\s*\+|\bf["']\s*{SQL}[^"']*\{{|`\s*{SQL}[^`]*\$\{{|["']\s*{SQL}[^"]*["']\s*%\s""",
       "SQL built from user input", "Use a parameterised query or a prepared statement."),
    _r("command-injection", "security", "high", "python",
       r"shell\s*=\s*True|os\.system\(", "Shell command can be injected",
       "Pass a list of arguments to subprocess.run without shell=True."),
    _r("dynamic-eval", "security", "high", "python js",
       r"(?<![\w.])eval\(|new Function\(", "Dynamic code execution", "Parse the input instead of executing it."),
    _r("xss", "security", "high", "js",
       r"dangerouslySetInnerHTML|\.innerHTML\s*=(?!=)", "Unescaped HTML",
       "Render as text, or sanitise the HTML first."),
    _r("tls-disabled", "security", "high", "python js",
       r"verify\s*=\s*False|rejectUnauthorized\s*:\s*false", "TLS verification disabled",
       "Keep certificate checks on and trust the right CA instead."),
    _r("weak-hash", "security", "medium", "",
       r"""(?i)hashlib\.(md5|sha1)\(|getInstance\("(MD5|SHA-?1)"\)|createHash\(["'](md5|sha1)["']\)""",
       "Weak hash", "Use SHA-256, or bcrypt/argon2 for passwords."),
    _r("swallowed-error", "reliability", "medium", "",
       r"catch\s*(\([^)]*\))?\s*\{\s*\}|except[^:]*:\s*pass\b|^\s*except\s*:",
       "Error is swallowed", "Catch the specific exception, then handle or log it."),
    _r("missing-timeout", "reliability", "medium", "python",
       r"requests\.(get|post|put|delete|patch)\((?!.*timeout)[^#]*\)\s*(\.|$)", "HTTP call has no timeout",
       "Pass timeout= so a slow upstream cannot hang this process."),
    _r("mutable-default", "reliability", "medium", "python",
       r"def \w+\(.*=\s*(\[\]|\{\})", "Mutable default argument", "Default to None and create the value inside."),
    _r("string-identity", "reliability", "medium", "java",
       r"""\w+(\(\))?\s*[!=]=\s*"[^"]*\"""", "Strings compared by reference", 'Use "value".equals(other).'),
    _r("select-star", "performance", "low", "",
       r"(?i)\bselect\s+\*\s+from\b", "SELECT * fetches unused columns", "List the columns you need."),
    _r("blocking-io", "performance", "medium", "js",
       r"\b(readFileSync|writeFileSync|execSync)\(", "Blocking I/O on the event loop",
       "Use the async version."),
]

LOOP = re.compile(r"^\s*(for|while)\b|\.forEach\(|\.map\(")
REMOTE_CALL = re.compile(
    r"\.(findById|findOne|findBy\w+|execute|executeQuery|query|fetchone)\(|\bfetch\(|requests\.\w+\(|axios\."
)
LOOP_WINDOW = 6


def _indent(text: str) -> int:
    return len(text) - len(text.lstrip())


def _finding(rule_id, agent, severity, path, line, evidence, title, fix, source="rule"):
    return {
        "rule": rule_id, "agent": agent, "severity": severity, "path": path, "line": line,
        "evidence": evidence.strip(), "title": title, "fix": fix, "source": source,
    }


def _n_plus_one(file: ChangedFile) -> list[dict]:
    """A query or HTTP call indented under a loop runs once per item."""
    found = []
    lines = file["added"]
    for i, start in enumerate(lines):
        if not LOOP.search(start["text"]):
            continue
        for item in lines[i + 1 : i + 1 + LOOP_WINDOW]:
            if item["text"].strip() and _indent(item["text"]) <= _indent(start["text"]):
                break
            if REMOTE_CALL.search(item["text"]):
                found.append(_finding(
                    "n-plus-one", "performance", "high", file["path"], item["line"], item["text"],
                    "Query or network call inside a loop", "Load everything in one batched call before the loop.",
                ))
                break
    return found


def run_rules(agent: str, files: list[ChangedFile]) -> list[dict]:
    found = []
    for file in files:
        for item in file["added"]:
            for rule in RULES:
                if rule.agent != agent or (rule.langs and file["lang"] not in rule.langs):
                    continue
                if rule.pattern.search(item["text"]):
                    found.append(_finding(rule.id, agent, rule.severity, file["path"], item["line"],
                                          item["text"], rule.title, rule.fix))
        if agent == "performance":
            found += _n_plus_one(file)
    if agent == "testing":
        found += _missing_tests(files)
    return found


def _missing_tests(files: list[ChangedFile], min_lines: int = 8) -> list[dict]:
    if any(f["is_test"] for f in files):
        return []
    found = []
    for file in files:
        code = [a for a in file["added"] if a["text"].strip() and not COMMENT.match(a["text"])]
        if file["lang"] not in ("other", "sql") and len(code) >= min_lines:
            found.append(_finding("missing-tests", "testing", "low", file["path"], code[0]["line"], code[0]["text"],
                                  "New code without tests", "Add a test that covers the new behaviour."))
    return found

"""Review a diff from the terminal: git diff main | python -m reviewgraph"""

import sys

from .service import ReviewService


def main() -> int:
    diff = open(sys.argv[1]).read() if len(sys.argv) > 1 else sys.stdin.read()
    review = ReviewService.from_env(":memory:").start(diff)
    for f in review["findings"]:
        print(f"{f['severity']:<8} {f['path']}:{f['line']}  {f['title']}\n         {f['fix']}")
    print(f"\n{len(review['findings'])} finding(s), {len(review['dropped'])} dropped by the critic")
    return 1 if review["status"] == "waiting" else 0  # non-zero fails a CI job on serious findings


if __name__ == "__main__":
    sys.exit(main())

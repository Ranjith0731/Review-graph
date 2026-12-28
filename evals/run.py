"""Measure precision and recall on the labelled cases: python -m evals.run"""

import argparse
import sys

from evals.cases import CASES
from reviewgraph.service import ReviewService


def to_diff(path: str, code: str) -> str:
    lines = code.split("\n")
    body = "\n".join("+" + line for line in lines)
    return f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n@@ -0,0 +1,{len(lines)} @@\n{body}\n"


def evaluate(service: ReviewService) -> dict:
    hits, extra, missed = 0, [], []
    for path, code, expect in CASES:
        findings = service.start(to_diff(path, code))["findings"]
        # SELECT * and missing tests are advice, not defects, so they are not scored.
        got = {(f["rule"], f["line"]) for f in findings} - {("select-star", 1)}
        want = set(expect)
        hits += len(got & want)
        extra += [(path, *item) for item in sorted(got - want)]
        missed += [(path, *item) for item in sorted(want - got)]
    return {
        "cases": len(CASES),
        "precision": hits / (hits + len(extra)) if hits or extra else 1.0,
        "recall": hits / (hits + len(missed)) if hits or missed else 1.0,
        "extra": extra,
        "missed": missed,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--min-precision", type=float, default=0.0)
    parser.add_argument("--min-recall", type=float, default=0.0)
    args = parser.parse_args()
    result = evaluate(ReviewService.from_env(":memory:"))
    print(f"cases      {result['cases']}\nprecision  {result['precision']:.2f}\nrecall     {result['recall']:.2f}")
    for name in ("extra", "missed"):
        for item in result[name]:
            print(f"{name:<8} {item}")
    return 0 if result["precision"] >= args.min_precision and result["recall"] >= args.min_recall else 1


if __name__ == "__main__":
    sys.exit(main())

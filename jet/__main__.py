"""Command line: python -m jet [generate|test|score|memo|all]"""
from __future__ import annotations

import argparse
from pathlib import Path

from . import generate, memo, run, score

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m jet", description=__doc__)
    parser.add_argument("step", nargs="?", default="all",
                        choices=["generate", "test", "score", "memo", "all"])
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    parser.add_argument("--output", type=Path, default=ROOT / "output")
    parser.add_argument("--working-paper", type=Path, default=ROOT / "working-paper")
    args = parser.parse_args()

    if args.step in ("generate", "all"):
        ledger = generate.build()
        generate.write(ledger, args.data)
        print(f"generate: {len(ledger.events):,} journals written to {args.data}")
    if args.step in ("test", "all"):
        summary = run.run(args.data, args.output)
        c = summary["completeness"]
        print(f"test:     {c['journals']:,} journals, {c['lines']:,} lines tested; schedules in {args.output}")
    if args.step in ("score", "all"):
        results = score.score(args.data, args.output)["tests"]
        found = sum(r["planted_found"] for r in results if not r["test"].startswith("5a"))
        total = sum(r["planted"] for r in results if not r["test"].startswith("5a"))
        print(f"score:    {found} of {total} planted items found (see output/scorecard.json)")
    if args.step in ("memo", "all"):
        for path in memo.write(args.data, args.output, args.working_paper):
            print(f"memo:     {path}")


if __name__ == "__main__":
    main()

"""Run one of the example pipelines from the command line."""

import argparse
import json
import sys
from typing import Optional, Sequence

from proto2.pipeline import Failed
from proto2.steps.inventory import inventory_totals
from proto2.steps.text_summary import text_summary


def main(argv: Optional[Sequence[str]] = None) -> int:
    examples = {"text-summary": text_summary, "inventory-totals": inventory_totals}
    parser = argparse.ArgumentParser(description="Run a proto2 example pipeline.")
    parser.add_argument("pipeline", choices=examples)
    parser.add_argument("input", help="Input text or CSV. Pass - to read stdin.")
    args = parser.parse_args(argv)

    source = sys.stdin.read() if args.input == "-" else args.input
    result = examples[args.pipeline].run(source)
    if isinstance(result, Failed):
        print(f"{result.step}: {result.error}", file=sys.stderr)
        return 1

    print(json.dumps(result.value, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())

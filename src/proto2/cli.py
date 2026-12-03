"""Run one of the example pipelines from the command line."""

import argparse
import json
import sys
from typing import Optional, Sequence

from proto2.pipeline import Failed
from proto2.steps.data_generation import GenerationRequest, data_generation
from proto2.steps.inventory import inventory_totals
from proto2.steps.text_summary import text_summary


def main(argv: Optional[Sequence[str]] = None) -> int:
    examples = {"text-summary": text_summary, "inventory-totals": inventory_totals}
    parser = argparse.ArgumentParser(description="Run a proto2 pipeline.")
    commands = parser.add_subparsers(dest="pipeline", required=True)
    for name in examples:
        example = commands.add_parser(name)
        example.add_argument("input", help="Input text or CSV. Pass - to read stdin.")

    generation = commands.add_parser("data_generation", help="Write synthetic recipe lots as CSV.")
    generation.add_argument("--recipes", type=int, default=10)
    generation.add_argument("--lots-per-recipe", type=int, default=4)
    generation.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)

    if args.pipeline == "data_generation":
        result = data_generation.run(
            GenerationRequest(sys.stdout, args.recipes, args.lots_per_recipe, args.seed)
        )
    else:
        source = sys.stdin.read() if args.input == "-" else args.input
        result = examples[args.pipeline].run(source)

    if isinstance(result, Failed):
        print(f"{result.step}: {result.error}", file=sys.stderr)
        return 1

    if args.pipeline != "data_generation":
        print(json.dumps(result.value, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())

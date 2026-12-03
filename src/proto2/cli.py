"""Run a registered proto2 pipeline from the command line."""

import argparse
import sys
from typing import Optional, Sequence

from proto2.commands import data_generation, data_serialization, data_synthesis, dataset_split

COMMANDS = (
    data_generation.command,
    data_serialization.command,
    data_synthesis.command,
    dataset_split.command,
)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Run a proto2 pipeline.")
    subparsers = parser.add_subparsers(dest="pipeline", required=True)

    for command in COMMANDS:
        options = {"help": command.help} if command.help is not None else {}
        subparser = subparsers.add_parser(command.name, **options)
        command.configure(subparser)
        subparser.set_defaults(handler=command.run)

    args = parser.parse_args(argv)
    return args.handler(args)


if __name__ == "__main__":
    sys.exit(main())

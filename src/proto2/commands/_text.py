"""Shared text input and JSON output for commands that use those formats."""

import json
import sys
from argparse import ArgumentParser, Namespace
from typing import Dict


def configure_input(parser: ArgumentParser) -> None:
    parser.add_argument("input", help="Input text or CSV. Pass - to read stdin.")


def read_input(args: Namespace) -> str:
    return sys.stdin.read() if args.input == "-" else args.input


def write_counts(counts: Dict[str, int]) -> None:
    print(json.dumps(counts, sort_keys=True))

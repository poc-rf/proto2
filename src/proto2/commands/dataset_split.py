from argparse import ArgumentParser, Namespace
from pathlib import Path

from proto2.commands.command import Command
from proto2.steps.dataset_split import (
    DEFAULT_CV_OUTPUT,
    DEFAULT_SEED,
    DEFAULT_TEST_FRACTION,
    DatasetSplitRequest,
    DatasetSplitResult,
    dataset_split,
)


def configure(parser: ArgumentParser) -> None:
    parser.add_argument("source", nargs="?", type=Path, default=DEFAULT_CV_OUTPUT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_CV_OUTPUT.parent)
    parser.add_argument(
        "--test-fraction", type=float, default=DEFAULT_TEST_FRACTION,
        help="Fraction of recipe IDs assigned to test (default: %(default)s).",
    )
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)


def read_input(args: Namespace) -> DatasetSplitRequest:
    return DatasetSplitRequest(args.source, args.output_dir, args.test_fraction, args.seed)


def write_output(result: DatasetSplitResult) -> None:
    for name, partition in (("Train", result.train), ("Test", result.test)):
        print(f"{name}: {partition.recipes} recipes, {partition.rows} rows -> {partition.path}")


command = Command(
    name="dataset_split",
    pipeline=dataset_split,
    configure=configure,
    read_input=read_input,
    write_output=write_output,
    help="Split the synthesized dataset into train and test by recipe ID.",
)

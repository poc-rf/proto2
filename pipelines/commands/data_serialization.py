from argparse import ArgumentParser, Namespace
from pathlib import Path

from pipelines.commands.command import Command
from pipelines.steps.data_serialization import (
    DEFAULT_OUTPUT,
    SerializedData,
    SerializationRequest,
    data_serialization,
)


def configure(parser: ArgumentParser) -> None:
    parser.add_argument("raw_directory", type=Path, help="Directory to search recursively for CSV files.")
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="Output Parquet path (default: %(default)s).",
    )


def read_input(args: Namespace) -> SerializationRequest:
    return SerializationRequest(args.raw_directory, args.output)


def write_output(result: SerializedData) -> None:
    print(f"Wrote {result.rows} rows from {result.files} CSV files to {result.output}")


command = Command(
    name="data_serialization",
    pipeline=data_serialization,
    configure=configure,
    read_input=read_input,
    write_output=write_output,
    help="Combine CSV files under a raw directory into one Parquet file.",
)

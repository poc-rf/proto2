from argparse import ArgumentParser, Namespace
from pathlib import Path

from pipelines.commands.command import Command
from pipelines.steps.data_synthesis import (
    DEFAULT_CV_OUTPUT,
    DEFAULT_MV_INPUT,
    CvSynthesisRequest,
    CvSynthesisResult,
    data_synthesis,
)


def configure(parser: ArgumentParser) -> None:
    parser.add_argument(
        "source", nargs="?", type=Path, default=DEFAULT_MV_INPUT,
        help="MV Parquet (default: %(default)s).",
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_CV_OUTPUT)
    parser.add_argument("--seed", type=int, default=42)


def read_input(args: Namespace) -> CvSynthesisRequest:
    return CvSynthesisRequest(args.source, args.output, args.seed)


def write_output(result: CvSynthesisResult) -> None:
    print(f"Wrote {result.rows} synthetic CD rows to {result.output}")


command = Command(
    name="data_synthesis",
    pipeline=data_synthesis,
    configure=configure,
    read_input=read_input,
    write_output=write_output,
    help="Append synthetic LOT-level CD in nm to the serialized data.",
)

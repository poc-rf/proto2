"""Connect a pipeline to its command-line input and output."""

import sys
from argparse import ArgumentParser, Namespace
from dataclasses import dataclass
from typing import Callable, Generic, Optional, TypeVar

from pipelines.pipeline import Failed, Pipeline

Input = TypeVar("Input")
Output = TypeVar("Output")


@dataclass(frozen=True)
class Command(Generic[Input, Output]):
    """Describe a command whose input and output match its pipeline's types."""

    name: str
    pipeline: Pipeline[Input, Output]
    configure: Callable[[ArgumentParser], None]
    read_input: Callable[[Namespace], Input]
    write_output: Optional[Callable[[Output], None]] = None
    help: Optional[str] = None

    def run(self, args: Namespace) -> int:
        result = self.pipeline.run(self.read_input(args))
        if isinstance(result, Failed):
            print(f"{result.step}: {result.error}", file=sys.stderr)
            return 1

        if self.write_output is not None:
            self.write_output(result.value)
        return 0

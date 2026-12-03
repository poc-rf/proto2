"""Run named transformations in order and report the first failure."""

from dataclasses import dataclass
from typing import Callable, Generic, Tuple, TypeVar, Union, cast

Input = TypeVar("Input")
Output = TypeVar("Output")
Next = TypeVar("Next")


@dataclass(frozen=True)
class Completed(Generic[Output]):
    value: Output


@dataclass(frozen=True)
class Failed:
    step: str
    error: Exception


RunResult = Union[Completed[Output], Failed]


@dataclass(frozen=True)
class _Step:
    name: str
    apply: Callable[[object], object]


def _make_step(name: str, transform: Callable[[Input], Output]) -> _Step:
    def apply(value: object) -> object:
        return transform(cast(Input, value))

    return _Step(name, apply)


@dataclass(frozen=True)
class Pipeline(Generic[Input, Output]):
    """Build pipelines with start(); then() connects matching step types."""

    _steps: Tuple[_Step, ...]

    @staticmethod
    def start(name: str, transform: Callable[[Input], Output]) -> "Pipeline[Input, Output]":
        return Pipeline((_make_step(name, transform),))

    def then(self, name: str, transform: Callable[[Output], Next]) -> "Pipeline[Input, Next]":
        return Pipeline(self._steps + (_make_step(name, transform),))

    def run(self, value: Input) -> RunResult[Output]:
        current: object = value
        for step in self._steps:
            try:
                current = step.apply(current)
            except Exception as error:
                return Failed(step.name, error)
        return Completed(cast(Output, current))

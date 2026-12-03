import sys
from argparse import ArgumentParser, Namespace

from proto2.commands.command import Command
from proto2.steps.data_generation import GenerationRequest, data_generation


def configure(parser: ArgumentParser) -> None:
    parser.add_argument("--recipes", type=int, default=10)
    parser.add_argument("--lots-per-recipe", type=int, default=4)
    parser.add_argument("--seed", type=int, default=42)


def read_input(args: Namespace) -> GenerationRequest:
    return GenerationRequest(
        output=sys.stdout,
        recipes=args.recipes,
        lots_per_recipe=args.lots_per_recipe,
        seed=args.seed,
    )


command = Command(
    name="data_generation",
    pipeline=data_generation,
    configure=configure,
    read_input=read_input,
    help="Write synthetic recipe lots as CSV.",
)

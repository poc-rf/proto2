from proto2.commands import _text
from proto2.commands.command import Command
from proto2.steps.text_summary import text_summary

command = Command(
    name="text-summary",
    pipeline=text_summary,
    configure=_text.configure_input,
    read_input=_text.read_input,
    write_output=_text.write_counts,
)

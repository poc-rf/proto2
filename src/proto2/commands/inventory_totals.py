from proto2.commands import _text
from proto2.commands.command import Command
from proto2.steps.inventory import inventory_totals

command = Command(
    name="inventory-totals",
    pipeline=inventory_totals,
    configure=_text.configure_input,
    read_input=_text.read_input,
    write_output=_text.write_counts,
)

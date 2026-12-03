"""Total inventory quantities by SKU from a CSV with sku and quantity columns."""

import csv
from dataclasses import dataclass
from io import StringIO
from typing import Dict, List

from proto2.pipeline import Pipeline


@dataclass(frozen=True)
class InventoryItem:
    sku: str
    quantity: int


def read_csv(text: str) -> List[List[str]]:
    return list(csv.reader(StringIO(text, newline=""), strict=True))


def validate_rows(rows: List[List[str]]) -> List[InventoryItem]:
    if not rows or rows[0] != ["sku", "quantity"]:
        raise ValueError("expected CSV header: sku,quantity")

    items = []
    for record, row in enumerate(rows[1:], start=2):
        if len(row) != 2 or not row[0].strip():
            raise ValueError(f"record {record} must contain a SKU and a quantity")
        sku, raw_quantity = row
        items.append(InventoryItem(sku.strip(), parse_quantity(raw_quantity, record)))
    return items


def parse_quantity(raw_quantity: str, record: int) -> int:
    try:
        quantity = int(raw_quantity)
    except ValueError as error:
        raise ValueError(f"record {record} quantity must be an integer") from error
    if quantity < 0:
        raise ValueError(f"record {record} quantity must be non-negative")
    return quantity


def total_by_sku(items: List[InventoryItem]) -> Dict[str, int]:
    totals: Dict[str, int] = {}
    for item in items:
        totals[item.sku] = totals.get(item.sku, 0) + item.quantity
    return totals


inventory_totals = (
    Pipeline.start("read_csv", read_csv)
    .then("validate_rows", validate_rows)
    .then("total_by_sku", total_by_sku)
)

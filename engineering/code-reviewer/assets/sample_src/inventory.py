"""Small inventory helpers."""
from dataclasses import dataclass

MAX_ITEMS = 500


@dataclass
class Item:
    sku: str
    qty: int


def total_quantity(items):
    return sum(i.qty for i in items)


def find_item(items, sku):
    for item in items:
        if item.sku == sku:
            return item
    return None


def restock(items, sku, amount):
    item = find_item(items, sku)
    if item is None:
        raise KeyError(sku)
    if item.qty + amount > MAX_ITEMS:
        raise ValueError("over capacity")
    item.qty += amount
    return item

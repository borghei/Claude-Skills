"""Small pricing helpers."""

TAX_RATE = 0.2


def net_price(gross: float, rate: float = TAX_RATE) -> float:
    """Return the price without tax."""
    return gross / (1 + rate)


def line_total(unit: float, quantity: int) -> float:
    """Return unit price times quantity."""
    return unit * quantity

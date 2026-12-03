def charge(amount, currency="EUR"):
    """Charge a customer."""
    return amount


def refund(charge_id, reason=None):
    """Refund a charge."""
    return charge_id


class Ledger:
    """Records movements."""

    def record(self, entry):
        return entry

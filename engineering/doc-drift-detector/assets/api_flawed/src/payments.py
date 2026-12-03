def charge(amount, currency="EUR", idempotency_key=None):
    """Charge a customer."""
    return amount


def refund(charge_id, reason=None):
    """Refund a charge."""
    return charge_id


def void(charge_id):
    """Void a charge."""
    return charge_id

# Payments API

### `charge(amount, currency)`

- `amount` (int): minor units
- `currency` (str): ISO code

### `refund(charge_id, reason)`

- `charge_id` (str): the charge to refund
- `reason` (str): free text

### `Ledger()`

Records movements.

### `Ledger.record(entry)`

- `entry` (dict): the movement

Use `print(result)` to inspect a result and `os.path.join(a, b)` for paths.
